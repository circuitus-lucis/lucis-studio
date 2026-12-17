import React from "react";
import { AbsoluteFill, Audio, Img, OffthreadVideo, Sequence, useVideoConfig } from "remotion";
import { CameraFxWrapper } from "./components/CameraFxWrapper";
import { KineticSubtitle, CueItem, WordItem } from "./components/KineticSubtitle";
import { LayoutQAProbe } from "./components/LayoutQAProbe";
import { OverlayCard, OverlayCardProps } from "./components/OverlayCard";

export interface TimelineClip {
  id: string;
  url?: string;
  isImage?: boolean;
  timeline_start: number;
  duration: number;
  in?: number;
  speed?: number;
  shake?: number;
  zoom_punch?: number;
  glitch?: boolean;
  cardProps?: OverlayCardProps;
  volume?: number;
}

export interface MasterCompositionProps {
  videoClips: TimelineClip[];
  overlayClips: TimelineClip[];
  audioClips: TimelineClip[];
  subtitles?: {
    enabled?: boolean;
    cues: CueItem[];
    words: WordItem[];
    topY?: number;
    boxWidth?: number;
    fontSize?: number;
    secondaryFontSize?: number;
    accentColor?: string;
    highlightWords?: string[];
    styleMode?: "pop" | "neon" | "clean" | "static";
  };
  qa?: boolean;
}

export const MasterComposition: React.FC<MasterCompositionProps> = ({
  videoClips = [],
  overlayClips = [],
  audioClips = [],
  subtitles,
  qa,
}) => {
  const { fps } = useVideoConfig();

  return (
    <AbsoluteFill style={{ backgroundColor: "#000000" }}>
      {videoClips.map((clip) => {
        const from = Math.max(0, Math.round(clip.timeline_start * fps));
        const dur = Math.max(1, Math.round(clip.duration * fps));
        const trimIn = Math.max(0, Math.round((clip.in ?? 0) * fps));
        return (
          <Sequence key={clip.id} from={from} durationInFrames={dur}>
            <CameraFxWrapper
              shake={clip.shake ?? 0}
              zoomPunch={clip.zoom_punch ?? 0}
              glitch={clip.glitch ?? false}
            >
              {clip.url &&
                (clip.isImage ? (
                  <Img
                    src={clip.url}
                    style={{ width: "100%", height: "100%", objectFit: "cover" }}
                  />
                ) : (
                  <OffthreadVideo
                    src={clip.url}
                    startFrom={trimIn}
                    playbackRate={clip.speed ?? 1}
                    muted
                    style={{ width: "100%", height: "100%", objectFit: "cover" }}
                  />
                ))}
            </CameraFxWrapper>
          </Sequence>
        );
      })}

      {overlayClips.map((clip) => {
        const from = Math.max(0, Math.round(clip.timeline_start * fps));
        const dur = Math.max(1, Math.round(clip.duration * fps));
        return (
          <Sequence key={clip.id} from={from} durationInFrames={dur}>
            {clip.cardProps ? (
              <OverlayCard {...clip.cardProps} qa={false} />
            ) : clip.url ? (
              clip.isImage ? (
                <Img src={clip.url} style={{ width: "100%", height: "100%", objectFit: "contain" }} />
              ) : (
                <OffthreadVideo
                  src={clip.url}
                  transparent
                  muted
                  style={{ width: "100%", height: "100%", objectFit: "contain" }}
                />
              )
            ) : null}
          </Sequence>
        );
      })}

      {audioClips.map((ac) => {
        if (!ac.url) return null;
        const from = Math.max(0, Math.round(ac.timeline_start * fps));
        const dur = Math.max(1, Math.round(ac.duration * fps));
        const trimIn = Math.max(0, Math.round((ac.in ?? 0) * fps));
        return (
          <Sequence key={ac.id} from={from} durationInFrames={dur}>
            <Audio src={ac.url} startFrom={trimIn} volume={ac.volume ?? 1} playbackRate={ac.speed ?? 1} />
          </Sequence>
        );
      })}

      {subtitles?.enabled && (
        <KineticSubtitle
          cues={subtitles.cues}
          words={subtitles.words}
          topY={subtitles.topY}
          boxWidth={subtitles.boxWidth}
          fontSize={subtitles.fontSize}
          secondaryFontSize={subtitles.secondaryFontSize}
          accentColor={subtitles.accentColor}
          highlightWords={subtitles.highlightWords}
          styleMode={subtitles.styleMode}
          qa={false}
        />
      )}
      <LayoutQAProbe enabled={qa} />
    </AbsoluteFill>
  );
};
