import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";

export interface CameraFxProps {
  shake?: number;      // 0..1 震動強度
  zoomPunch?: number;  // 例如 0.15 代表進場瞬間放大 +15% 再回彈
  glitch?: boolean;    // 進場 5 幀色差抖動
  children: React.ReactNode;
}

export const CameraFxWrapper: React.FC<CameraFxProps> = ({
  shake = 0,
  zoomPunch = 0,
  glitch = false,
  children,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;

  // 確定性偽隨機震動（無狀態，跳格渲染完全一致）
  const sx = shake > 0 ? Math.sin(frame * 1.93) * Math.cos(frame * 0.77) * shake * 22 : 0;
  const sy = shake > 0 ? Math.cos(frame * 2.31) * Math.sin(frame * 1.13) * shake * 22 : 0;
  const rot = shake > 0 ? Math.sin(frame * 1.47) * shake * 1.4 : 0;

  const punchScale =
    zoomPunch > 0
      ? 1 + zoomPunch * interpolate(t, [0, 0.08, 0.28], [0, 1, 0], { extrapolateRight: "clamp" })
      : 1;

  const baseScale = shake > 0 ? 1.04 : 1.0;
  const glitchFilter =
    glitch && frame < 6
      ? `hue-rotate(${(frame % 2 === 0 ? 1 : -1) * 35}deg) contrast(1.25)`
      : undefined;

  return (
    <AbsoluteFill
      style={{
        transform: `translate(${sx.toFixed(2)}px, ${sy.toFixed(2)}px) rotate(${rot.toFixed(2)}deg) scale(${(baseScale * punchScale).toFixed(4)})`,
        filter: glitchFilter,
      }}
    >
      {children}
    </AbsoluteFill>
  );
};
