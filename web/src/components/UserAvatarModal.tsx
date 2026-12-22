import { RotateCcw, Upload, User, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

interface Props {
  open: boolean;
  currentAvatar: string;
  onClose: () => void;
  onSave: (dataUrl: string) => Promise<void>;
}

/**
 * 将用户选中的本地图片居中裁剪为 160×160 正方形并压缩为 Data URL。
 */
async function cropAvatarToDataUrl(file: File): Promise<string> {
  if (!file.type.startsWith("image/")) {
    throw new Error("请选择图片文件（PNG / JPG / WebP / GIF）");
  }
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error("图片读取失败，请换一张图片"));
      el.src = url;
    });

    const size = 160;
    const canvas = document.createElement("canvas");
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      throw new Error("浏览器不支持图片裁剪");
    }

    const side = Math.min(img.naturalWidth, img.naturalHeight);
    const sx = Math.max(0, (img.naturalWidth - side) / 2);
    const sy = Math.max(0, (img.naturalHeight - side) / 2);
    ctx.drawImage(img, sx, sy, side, side, 0, 0, size, size);

    const webp = canvas.toDataURL("image/webp", 0.85);
    if (webp.startsWith("data:image/webp")) {
      return webp;
    }
    return canvas.toDataURL("image/jpeg", 0.85);
  } finally {
    URL.revokeObjectURL(url);
  }
}

export function UserAvatarModal({ open, currentAvatar, onClose, onSave }: Props) {
  const [preview, setPreview] = useState(currentAvatar);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const fileRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    setPreview(currentAvatar);
    setErrorMsg("");
  }, [open, currentAvatar]);

  if (!open) return null;

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setErrorMsg("");
    try {
      const dataUrl = await cropAvatarToDataUrl(file);
      if (dataUrl.length > 290_000) {
        setErrorMsg("图片压缩后仍偏大，请换一张更小的图片");
        return;
      }
      setPreview(dataUrl);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "图片处理失败");
    }
  };

  const handleSave = async () => {
    setBusy(true);
    setErrorMsg("");
    try {
      await onSave(preview);
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "保存头像失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-dialog"
        style={{ width: "min(360px, 92vw)" }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-head">
          <div>
            <div className="modal-title">自定义头像</div>
            <div className="modal-subtitle">上传本地图片，自动居中裁剪为正方形并持久保存</div>
          </div>
          <button type="button" className="icon-btn-ghost" onClick={onClose} title="关闭">
            <X size={16} />
          </button>
        </div>

        <div className="avatar-modal-body">
          <div className="avatar-preview-box">
            {preview ? (
              <img src={preview} alt="我的头像预览" />
            ) : (
              <User size={28} strokeWidth={1.7} />
            )}
          </div>

          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            style={{ display: "none" }}
            onChange={(e) => void handleFileChange(e)}
          />

          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", justifyContent: "center" }}>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => fileRef.current?.click()}
            >
              <Upload size={12} /> 选择本地图片
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={!preview}
              onClick={() => setPreview("")}
            >
              <RotateCcw size={12} /> 恢复默认
            </button>
          </div>

          {errorMsg && <div className="collab-step-error" style={{ width: "100%" }}>{errorMsg}</div>}
        </div>

        <div className="modal-foot">
          <span className="modal-mono-muted">160×160 · 本地保存</span>
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className="btn btn-sm" onClick={onClose}>
              取消
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={busy}
              onClick={() => void handleSave()}
            >
              {busy ? "保存中…" : "保存头像"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
