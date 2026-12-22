interface Props {
  size?: number;
  className?: string;
}

/**
 * 平台专属原创几何标识：多分支汇流协同徽标。
 * 顶部左/右隔离分支节点与中央协调节点向下对称汇流至主干交付节点，
 * 象征「多 Agent 协作 + Git Worktree 分支汇合」。
 */
export function BrandMark({ size = 19, className }: Props) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      {/* 左、右隔离分支汇流曲线 */}
      <path
        d="M6.25 8.5V10C6.25 12.6 8.3 13.7 12 14.3C15.7 13.7 17.75 12.6 17.75 10V8.5"
        stroke="currentColor"
        strokeWidth="1.9"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {/* 中央主干连线 */}
      <path
        d="M12 7.25V16.6"
        stroke="currentColor"
        strokeWidth="1.9"
        strokeLinecap="round"
      />
      {/* 左、右隔离分支节点（空心圆环） */}
      <circle cx="6.25" cy="6.25" r="2.15" stroke="currentColor" strokeWidth="1.8" />
      <circle cx="17.75" cy="6.25" r="2.15" stroke="currentColor" strokeWidth="1.8" />
      {/* 中央协调节点（实心圆点） */}
      <circle cx="12" cy="5.1" r="2.15" fill="currentColor" />
      {/* 底部主干交付节点（实心圆点） */}
      <circle cx="12" cy="18.6" r="2.3" fill="currentColor" />
    </svg>
  );
}
