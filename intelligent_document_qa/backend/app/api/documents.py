import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_document, get_owned_kb
from app.db import get_db
from app.models.knowledge import Document, DocumentChunk
from app.models.user import User
from app.schemas.knowledge import ChunkOut, ChunkPage, DocumentOut, DocumentPage
from app.services.audit import log_action
from app.services.ingestion import submit_document
from app.services.storage import (
    ALLOWED_TYPES, UploadRejected, delete_stored_file, get_extension, resolve_stored_path,
    sanitize_filename, save_upload,
)

router = APIRouter(tags=["documents"])


@router.post(
    "/api/knowledge-bases/{kb_id}/documents",
    response_model=DocumentOut,
    status_code=status.HTTP_201_CREATED,
)
def upload_document(
    kb_id: uuid.UUID,
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    kb = get_owned_kb(db, kb_id, user)
    filename = sanitize_filename(file.filename)
    ext = get_extension(filename)
    if ext not in ALLOWED_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的文件类型 {ext or '(无扩展名)'}，仅支持：{', '.join(sorted(ALLOWED_TYPES))}",
        )
    try:
        relative, size, checksum = save_upload(file.file, user.id, kb.id, ext)
    except UploadRejected as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    existing = db.scalar(
        select(Document.filename).where(Document.knowledge_base_id == kb.id, Document.checksum == checksum)
    )
    if existing is not None:
        delete_stored_file(relative)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"相同内容的文件已存在：{existing}")

    doc = Document(
        knowledge_base_id=kb.id,
        uploader_id=user.id,
        filename=filename,
        file_path=relative,
        mime_type=ALLOWED_TYPES[ext],
        file_size=size,
        checksum=checksum,
        status="pending",
    )
    db.add(doc)
    try:
        db.commit()
    except IntegrityError:  # 并发重复上传由唯一约束兜底
        db.rollback()
        delete_stored_file(relative)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="相同内容的文件已存在")
    log_action(db, "document_upload", user=user, resource_type="document",
               resource_id=str(doc.id), detail={"filename": filename, "size": size}, request=request)
    submit_document(doc.id)
    db.refresh(doc)  # 内联模式下可看到处理后的状态
    return doc


@router.get("/api/knowledge-bases/{kb_id}/documents", response_model=DocumentPage)
def list_documents(
    kb_id: uuid.UUID,
    status_filter: str | None = Query(None, alias="status"),
    q: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    kb = get_owned_kb(db, kb_id, user)
    stmt = select(Document).where(Document.knowledge_base_id == kb.id)
    if status_filter:
        stmt = stmt.where(Document.status == status_filter)
    if q:
        stmt = stmt.where(Document.filename.ilike(f"%{q.strip()}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.order_by(Document.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return DocumentPage(total=total, items=[DocumentOut.model_validate(d) for d in items])


@router.get("/api/documents/{doc_id}", response_model=DocumentOut)
def get_document(doc_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return get_owned_document(db, doc_id, user)


@router.get("/api/documents/{doc_id}/download")
def download_document(doc_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = get_owned_document(db, doc_id, user)  # 下载同样重新校验权限
    try:
        path = resolve_stored_path(doc.file_path)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文件不存在")
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="原始文件已丢失")
    return FileResponse(path, media_type=doc.mime_type, filename=doc.filename)


@router.delete("/api/documents/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    doc_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_owned_document(db, doc_id, user)
    relative, doc_pk, name = doc.file_path, doc.id, doc.filename
    db.execute(delete(Document).where(Document.id == doc_pk))  # 外键级联删除分块
    db.commit()
    delete_stored_file(relative)
    log_action(db, "document_delete", user=user, resource_type="document",
               resource_id=str(doc_pk), detail={"filename": name}, request=request)


@router.post("/api/documents/{doc_id}/reindex", response_model=DocumentOut)
def reindex_document(
    doc_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_owned_document(db, doc_id, user)
    if doc.status in ("processing", "pending"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="文档正在处理中，请稍后再试")
    doc.status = "pending"
    doc.error_message = None
    db.commit()
    log_action(db, "document_reindex", user=user, resource_type="document",
               resource_id=str(doc.id), request=request)
    submit_document(doc.id)
    db.refresh(doc)
    return doc


@router.get("/api/documents/{doc_id}/chunks", response_model=ChunkPage)
def list_chunks(
    doc_id: uuid.UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_owned_document(db, doc_id, user)
    total = db.scalar(select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == doc.id)) or 0
    rows = db.execute(
        select(
            DocumentChunk.id,
            DocumentChunk.chunk_index,
            DocumentChunk.content,
            DocumentChunk.char_count,
            DocumentChunk.page_number,
            DocumentChunk.meta,
            func.vector_dims(DocumentChunk.embedding).label("dim"),
        )
        .where(DocumentChunk.document_id == doc.id)
        .order_by(DocumentChunk.chunk_index)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [
        ChunkOut(
            id=r.id,
            chunk_index=r.chunk_index,
            content=r.content,
            char_count=r.char_count,
            page_number=r.page_number,
            page_end=(r.meta or {}).get("page_end"),
            heading=(r.meta or {}).get("heading"),
            has_embedding=r.dim is not None,
            embedding_dim=r.dim,
            source=(r.meta or {}).get("source", "text"),
            ocr_confidence=(r.meta or {}).get("ocr_confidence"),
        )
        for r in rows
    ]
    return ChunkPage(total=total, items=items)
