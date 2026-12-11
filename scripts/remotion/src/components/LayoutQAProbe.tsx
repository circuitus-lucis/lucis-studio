import React, { useEffect, useRef } from "react";
import { getInputProps, useCurrentFrame, useVideoConfig } from "remotion";

export interface SafeAreaSpec {
  left?: number;
  right?: number;
  top?: number;
  bottom?: number;
}

export interface LayoutQAProbeProps {
  enabled?: boolean;
  safeArea?: SafeAreaSpec;
}

interface QAIssue {
  code: "OUT" | "CLIP" | "SPILL" | "OVERLAP";
  target: string;
  detail: string;
}

function effectiveOpacity(el: Element): number {
  let op = 1;
  let cur: Element | null = el;
  while (cur) {
    const style = window.getComputedStyle(cur);
    if (style.display === "none" || style.visibility === "hidden") return 0;
    op *= parseFloat(style.opacity || "1");
    cur = cur.parentElement;
  }
  return op;
}

/**
 * In-page DOM layout QA probe (inspired by MIT cinematic-video-skill QAProbe).
 * Activates only when `enabled` or `inputProps.qa === true`.
 * Checks all visible `[data-qa]` nodes for:
 *   - OUT:     outside safe frame bounds
 *   - CLIP:    overflow hidden/clip cutting inner content
 *   - SPILL:   descendant text/element poking outside its container
 *   - OVERLAP: two unrelated `[data-qa]` boxes intersecting
 */
export const LayoutQAProbe: React.FC<LayoutQAProbeProps> = ({
  enabled,
  safeArea,
}) => {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  // 在 <Player>（操作面）裡呼叫 getInputProps() 會丟錯；那裡不跑排版探針，視為沒有輸入參數
  let inputProps: { qa?: boolean; safeArea?: SafeAreaSpec } = {};
  try {
    inputProps = getInputProps() as { qa?: boolean; safeArea?: SafeAreaSpec };
  } catch {
    inputProps = {};
  }
  const active = enabled ?? Boolean(inputProps?.qa);
  const frameRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!active) return;

    const frameRect = frameRef.current?.getBoundingClientRect();
    const ox = frameRect ? frameRect.left : 0;
    const oy = frameRect ? frameRect.top : 0;
    const sx = frameRect && frameRect.width > 1 ? width / frameRect.width : 1;
    const sy = frameRect && frameRect.height > 1 ? height / frameRect.height : 1;

    const toLocal = (r: DOMRect) => ({
      left: (r.left - ox) * sx,
      right: (r.right - ox) * sx,
      top: (r.top - oy) * sy,
      bottom: (r.bottom - oy) * sy,
      width: r.width * sx,
      height: r.height * sy,
    });

    const merged = { ...safeArea, ...inputProps?.safeArea };
    const safeLeft = merged.left ?? 48;
    const safeRight = width - (merged.right ?? 48);
    const safeTop = merged.top ?? 80;
    const safeBottom = height - (merged.bottom ?? 160);

    const nodes = Array.from(document.querySelectorAll("[data-qa]"));
    const visible: { name: string; el: HTMLElement; rect: ReturnType<typeof toLocal> }[] = [];
    const issues: QAIssue[] = [];

    for (const node of nodes) {
      if (!(node instanceof HTMLElement)) continue;
      if (effectiveOpacity(node) < 0.25) continue;
      const rect = toLocal(node.getBoundingClientRect());
      if (rect.width < 1 || rect.height < 1) continue;
      const name = node.getAttribute("data-qa") || "unnamed";
      visible.push({ name, el: node, rect });

      // 1. OUT: outside safe area
      const outEdges: string[] = [];
      if (rect.left < safeLeft - 1) outEdges.push(`left=${Math.round(rect.left)}<${safeLeft}`);
      if (rect.right > safeRight + 1) outEdges.push(`right=${Math.round(rect.right)}>${safeRight}`);
      if (rect.top < safeTop - 1) outEdges.push(`top=${Math.round(rect.top)}<${safeTop}`);
      if (rect.bottom > safeBottom + 1) outEdges.push(`bottom=${Math.round(rect.bottom)}>${safeBottom}`);
      if (outEdges.length > 0) {
        issues.push({ code: "OUT", target: name, detail: outEdges.join(",") });
      }

      // 2. CLIP: overflow cutting content
      const cs = window.getComputedStyle(node);
      const clipsX = cs.overflowX === "hidden" || cs.overflowX === "clip";
      const clipsY = cs.overflowY === "hidden" || cs.overflowY === "clip";
      if (
        (clipsX && node.scrollWidth > node.clientWidth + 2) ||
        (clipsY && node.scrollHeight > node.clientHeight + 2)
      ) {
        issues.push({
          code: "CLIP",
          target: name,
          detail: `scroll=${node.scrollWidth}x${node.scrollHeight}>client=${node.clientWidth}x${node.clientHeight}`,
        });
      }

      // 3. SPILL: direct/nested element poking outside container
      const descendants = Array.from(node.querySelectorAll("*"));
      for (const child of descendants) {
        if (!(child instanceof HTMLElement)) continue;
        if (effectiveOpacity(child) < 0.25) continue;
        const cr = toLocal(child.getBoundingClientRect());
        if (cr.width < 1 || cr.height < 1) continue;
        if (
          cr.left < rect.left - 4 ||
          cr.right > rect.right + 4 ||
          cr.top < rect.top - 4 ||
          cr.bottom > rect.bottom + 4
        ) {
          issues.push({
            code: "SPILL",
            target: name,
            detail: `child(${child.tagName.toLowerCase()})=${Math.round(cr.left)},${Math.round(cr.top)}..${Math.round(cr.right)},${Math.round(cr.bottom)}`,
          });
          break;
        }
      }
    }

    // 4. OVERLAP: two unrelated [data-qa] boxes intersecting
    for (let i = 0; i < visible.length; i++) {
      for (let j = i + 1; j < visible.length; j++) {
        const a = visible[i];
        const b = visible[j];
        if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
        const ix = Math.max(0, Math.min(a.rect.right, b.rect.right) - Math.max(a.rect.left, b.rect.left));
        const iy = Math.max(0, Math.min(a.rect.bottom, b.rect.bottom) - Math.max(a.rect.top, b.rect.top));
        if (ix > 4 && iy > 4) {
          issues.push({
            code: "OVERLAP",
            target: `${a.name}<->${b.name}`,
            detail: `${Math.round(ix)}x${Math.round(iy)}px`,
          });
        }
      }
    }

    const payload = {
      frame,
      checked: visible.length,
      status: issues.length === 0 ? "QA_OK" : "QA_FAIL",
      issues,
    };
    console.log(`QA_FRAME ${JSON.stringify(payload)}`);
  }, [active, frame, width, height, safeArea, inputProps]);

  if (!active) return null;
  return (
    <div
      ref={frameRef}
      style={{ position: "absolute", inset: 0, pointerEvents: "none" }}
    />
  );
};
