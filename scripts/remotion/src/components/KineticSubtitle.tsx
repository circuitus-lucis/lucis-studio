import React from "react";
import { AbsoluteFill, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { LayoutQAProbe } from "./LayoutQAProbe";

export interface WordItem {
  word: string;
  start: number;
  end: number;
  cue_index: number;
}

export interface CueItem {
  index: number;
  start: number;
  end: number;
  text: string;
}

export interface KineticSubtitleProps {
  cues: CueItem[];
  words: WordItem[];
  topY?: number;
  boxWidth?: number;
  fontSize?: number;
  secondaryFontSize?: number;
  accentColor?: string;
  baseColor?: string;
  highlightWords?: string[];
  styleMode?: "pop" | "neon" | "clean" | "static";
  qa?: boolean;
}

export const KineticSubtitle: React.FC<KineticSubtitleProps> = ({
  cues = [],
  words = [],
  topY = 1380,
  boxWidth = 820,
  fontSize = 56,
  secondaryFontSize,
  accentColor = "#FFD84D",
  baseColor = "#FFFFFF",
  highlightWords = [],
  styleMode = "pop",
  qa,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const now = frame / fps;

  const activeCue = cues.find((c) => now >= c.start && now <= c.end);
  if (!activeCue) return <LayoutQAProbe enabled={qa} />;

  // static：對應 talkcut 燒錄的靜態字幕（字幕稿校正後的整句文字，`|` 換行，無逐字動畫）
  if (styleMode === "static") {
    // 雙語：「中文 // English」→ 英文另起一行、字級較小（對應 talkcut subtitle.secondary）
    const [mainText, secondText] = activeCue.text.split(/\s*(?<!:)\/\/\s*/);
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <div
          data-qa="kinetic-subtitle"
          style={{
            position: "absolute",
            top: topY,
            left: (1080 - boxWidth) / 2,
            width: boxWidth,
            fontFamily: '"Heiti TC", "PingFang TC", "Noto Sans TC", sans-serif',
            fontWeight: 500,
            fontSize,
            lineHeight: 1.3,
            whiteSpace: "pre-line",
            textAlign: "center",
            color: baseColor,
            WebkitTextStroke: "6px #000000",
            paintOrder: "stroke fill",
            textShadow: "0 3px 8px rgba(0,0,0,0.6)",
          }}
        >
          {mainText.replace(/\|/g, "\n")}
          {secondText && (
            <div style={{ fontSize: secondaryFontSize ?? Math.round(fontSize * 0.7), fontFamily: '"Inter", "Helvetica Neue", sans-serif',
              WebkitTextStroke: "4px #000000", marginTop: 6 }}>
              {secondText}
            </div>
          )}
        </div>
        <LayoutQAProbe enabled={qa} />
      </AbsoluteFill>
    );
  }

  const cueWords = words.filter((w) => w.cue_index === activeCue.index);
  const cueInFrame = Math.max(0, Math.round((now - activeCue.start) * fps));
  const enterScale = spring({
    frame: cueInFrame,
    fps,
    config: { damping: 14, stiffness: 260, mass: 0.6 },
  });

  const hiSet = new Set(highlightWords.map((s) => s.toLowerCase()));

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <div
        data-qa="kinetic-subtitle"
        style={{
          position: "absolute",
          top: topY,
          left: (1080 - boxWidth) / 2,
          width: boxWidth,
          padding: "10px 16px",
          boxSizing: "border-box",
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          alignItems: "center",
          gap: "4px 6px",
          fontFamily: '"PingFang TC", "Heiti TC", "Noto Sans TC", sans-serif',
          fontWeight: 800,
          fontSize,
          lineHeight: 1.28,
          transform: `scale(${0.86 + 0.14 * enterScale})`,
          textAlign: "center",
        }}
      >
        {cueWords.length > 0 ? (
          cueWords.map((w, i) => {
            const isActive = now >= w.start && now <= w.end + 0.08;
            const isPast = now > w.end + 0.08;
            const isEmphasis = hiSet.has(w.word.toLowerCase());
            const wordFrame = Math.max(0, Math.round((now - w.start) * fps));
            const pop =
              now >= w.start
                ? spring({
                    frame: wordFrame,
                    fps,
                    config: { damping: 12, stiffness: 320, mass: 0.45 },
                  })
                : 0;
            const scale = isActive
              ? 1 + (styleMode === "pop" ? 0.18 : 0.08) * pop
              : 1;
            const color = isActive || isEmphasis ? accentColor : baseColor;
            const glow =
              styleMode === "neon" && (isActive || isEmphasis)
                ? `0 0 22px ${accentColor}cc, 0 4px 10px rgba(0,0,0,0.85)`
                : "0 4px 12px rgba(0,0,0,0.85)";
            return (
              <span
                key={`${w.cue_index}-${i}`}
                style={{
                  display: "inline-block",
                  color,
                  opacity: isPast || isActive ? 1 : 0.72,
                  transform: `scale(${scale})`,
                  WebkitTextStroke: "3px #000000",
                  paintOrder: "stroke fill",
                  textShadow: glow,
                }}
              >
                {w.word}
              </span>
            );
          })
        ) : (
          <span
            style={{
              color: baseColor,
              WebkitTextStroke: "3px #000000",
              paintOrder: "stroke fill",
              textShadow: "0 4px 12px rgba(0,0,0,0.85)",
            }}
          >
            {activeCue.text.replace(/\|/g, "\n")}
          </span>
        )}
      </div>
      <LayoutQAProbe enabled={qa} />
    </AbsoluteFill>
  );
};
