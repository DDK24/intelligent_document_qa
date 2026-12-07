import type { ReactNode } from "react";

export default function Modal(props: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  return (
    <div className="modal-mask" onClick={props.onClose}>
      <div className={`modal${props.wide ? " wide" : ""}`} onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <h3>{props.title}</h3>
          <button className="link-btn" onClick={props.onClose}>关闭</button>
        </div>
        <div className="modal-body">{props.children}</div>
      </div>
    </div>
  );
}
