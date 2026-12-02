import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { LayoutQAProbe } from "./LayoutQAProbe";

export interface OverlayCardProps {
  variant?: "stat_burst" | "chapter" | "callout";
  tag?: string;
  value?: string;
  headline?: string;
  subtitle?: string;
  accentColor?: string;
  topY?: number;
  qa?: boolean;
}

export const OverlayCard: React.FC<OverlayCardProps> = ({
  variant = "stat_burst",
  tag = "FOCUS",
  value = "10X",
  headline = "關鍵突破",
  subtitle = "",
  accentColor = "#FFD84D",
  topY = 300,
  qa,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const enter = spring({
    frame,
    fps,
    config: { damping: 11, stiffness: 220, mass: 0.7 },
  });
  const exit = interpolate(
    frame,
    [Math.max(0, durationInFrames - 10), durationInFrames],
    [1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );
  const opacity = Math.min(1, frame / 5) * exit;
  const scale = interpolate(enter, [0, 1], [0.65, 1]);
  const rotateY = interpolate(enter, [0, 1], [-22, 0]);
  const translateY = interpolate(enter, [0, 1], [45, 0]);

  return (
    <AbsoluteFill
      style={{
        backgroundColor: "transparent",
        perspective: 1200,
        fontFamily: '"PingFang TC", "Heiti TC", "Noto Sans TC", sans-serif',
      }}
    >
      <div
        style={{
          position: "absolute",
          top: topY,
          left: 90,
          width: 900,
          opacity,
          transform: `translateY(${translateY}px) scale(${scale}) rotateY(${rotateY}deg)`,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
        }}
      >
        <div
          data-qa={`overlay-card:${variant}`}
          style={{
            background: "rgba(14, 14, 20, 0.84)",
            border: `3px solid ${accentColor}`,
            borderRadius: 28,
            padding: variant === "stat_burst" ? "34px 48px" : "28px 40px",
            boxShadow: `0 20px 60px rgba(0,0,0,0.55), 0 0 36px ${accentColor}44`,
            textAlign: "center",
            maxWidth: 860,
          }}
        >
          {tag && (
            <div
              style={{
                display: "inline-block",
                backgroundColor: accentColor,
                color: "#111115",
                fontWeight: 800,
                fontSize: 28,
                padding: "6px 20px",
                borderRadius: 999,
                letterSpacing: 2,
                marginBottom: 14,
              }}
            >
              {tag}
            </div>
          )}
          {variant === "stat_burst" && value && (
            <div
              style={{
                fontSize: 128,
                fontWeight: 900,
                lineHeight: 1.05,
                color: accentColor,
                textShadow: `0 8px 28px ${accentColor}66`,
              }}
            >
              {value}
            </div>
          )}
          {headline && (
            <div
              style={{
                fontSize: variant === "chapter" ? 56 : 44,
                fontWeight: 800,
                color: "#FFFFFF",
                lineHeight: 1.3,
                marginTop: variant === "stat_burst" ? 10 : 0,
              }}
            >
              {headline}
            </div>
          )}
          {subtitle && (
            <div
              style={{
                fontSize: 32,
                fontWeight: 500,
                color: "#D4D4D8",
                lineHeight: 1.4,
                marginTop: 10,
              }}
            >
              {subtitle}
            </div>
          )}
        </div>
      </div>
      <LayoutQAProbe enabled={qa} />
    </AbsoluteFill>
  );
};
