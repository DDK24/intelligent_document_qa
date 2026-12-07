"""创建或提升管理员账号。

用法（在 backend 目录、已激活虚拟环境）：
    python -m scripts.create_admin --username admin --password "Admin12345"
    python -m scripts.create_admin --username alice --promote    # 将已有用户提升为管理员
"""
import argparse
import sys

from sqlalchemy import select

from app.core.security import hash_password
from app.db import SessionLocal
from app.models.user import User
from app.schemas.auth import validate_password_strength


def main() -> int:
    parser = argparse.ArgumentParser(description="创建/提升管理员")
    parser.add_argument("--username", required=True)
    parser.add_argument("--password")
    parser.add_argument("--email")
    parser.add_argument("--promote", action="store_true", help="仅把已有用户提升为管理员")
    args = parser.parse_args()

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == args.username))
        if args.promote:
            if user is None:
                print(f"用户 {args.username} 不存在", file=sys.stderr)
                return 1
            user.role = "admin"
            db.commit()
            print(f"已将 {args.username} 提升为管理员")
            return 0
        if user is not None:
            print(f"用户 {args.username} 已存在；如需提升权限请加 --promote", file=sys.stderr)
            return 1
        if not args.password:
            print("创建用户必须提供 --password", file=sys.stderr)
            return 1
        try:
            validate_password_strength(args.password)
        except ValueError as exc:
            print(f"密码不符合要求：{exc}", file=sys.stderr)
            return 1
        db.add(User(username=args.username, email=args.email,
                    password_hash=hash_password(args.password), role="admin"))
        db.commit()
        print(f"管理员 {args.username} 已创建")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
