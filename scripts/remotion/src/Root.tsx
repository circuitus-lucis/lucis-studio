import React from "react";
import { Composition } from "remotion";
import { OverlayCard, OverlayCardProps } from "./components/OverlayCard";
import { KineticSubtitle, KineticSubtitleProps } from "./components/KineticSubtitle";
import { MasterComposition, MasterCompositionProps } from "./MasterComposition";

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="StatBurst3D"
        component={OverlayCard as unknown as React.FC<Record<string, unknown>>}
        durationInFrames={90}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{
          variant: "stat_burst",
          tag: "KEY METRIC",
          value: "10X",
          headline: "剪輯效率暴增",
          subtitle: "規格驅動多引擎自動合成",
          accentColor: "#FFD84D",
          topY: 320,
        } satisfies OverlayCardProps}
        calculateMetadata={({ props }) => {
          const p = props as Record<string, unknown>;
          const fps = Number(p.fps || 30);
          const dur = Number(p.durationSec || 3);
          return { durationInFrames: Math.max(1, Math.round(dur * fps)), fps };
        }}
      />
      <Composition
        id="KineticSubtitlesOnly"
        component={KineticSubtitle as unknown as React.FC<Record<string, unknown>>}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{
          cues: [{ index: 0, start: 0, end: 3, text: "這是一段誇張動態字幕測試" }],
          words: [
            { word: "這是", start: 0.1, end: 0.5, cue_index: 0 },
            { word: "一段", start: 0.5, end: 0.9, cue_index: 0 },
            { word: "誇張", start: 0.9, end: 1.5, cue_index: 0 },
            { word: "動態字幕", start: 1.5, end: 2.3, cue_index: 0 },
            { word: "測試", start: 2.3, end: 2.9, cue_index: 0 },
          ],
          topY: 1380,
          fontSize: 56,
          accentColor: "#FFD84D",
          styleMode: "pop",
        } satisfies KineticSubtitleProps}
        calculateMetadata={({ props }) => {
          const p = props as Record<string, unknown>;
          const fps = Number(p.fps || 30);
          const dur = Number(p.durationSec || 10);
          return { durationInFrames: Math.max(1, Math.round(dur * fps)), fps };
        }}
      />
      <Composition
        id="MasterComposition"
        component={MasterComposition as unknown as React.FC<Record<string, unknown>>}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{
          videoClips: [],
          overlayClips: [],
          audioClips: [],
          subtitles: { enabled: false, cues: [], words: [] },
        } satisfies MasterCompositionProps}
        calculateMetadata={({ props }) => {
          const p = props as Record<string, unknown>;
          const fps = Number(p.fps || 30);
          const dur = Number(p.durationSec || 10);
          return { durationInFrames: Math.max(1, Math.round(dur * fps)), fps };
        }}
      />
    </>
  );
};
