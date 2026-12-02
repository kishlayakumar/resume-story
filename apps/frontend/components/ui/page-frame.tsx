import * as React from 'react';
import {
  BackgroundEffect,
  type BackgroundEffectKind,
} from '@/components/effects/background-effect';
import type { EffectIntensity } from '@/components/effects/gl-canvas';
import { cn } from '@/lib/utils';

export type PageFrameWidth = 'narrow' | 'default' | 'wide';
export type PageFrameHeight = 'auto' | 'screen';

const WIDTH: Record<PageFrameWidth, string> = {
  narrow: 'max-w-4xl',
  default: 'max-w-[86rem]',
  wide: 'max-w-[104rem]',
};

/**
 * The house page container: the content column, centred on the desk, with no frame of
 * its own (boxes inside carry the structure). The optional background effect is off
 * unless the user turns it on in Settings; `effect` picks which one. Server-safe.
 */
export function PageFrame({
  width = 'default',
  height = 'auto',
  effect = 'beams',
  effectIntensity = 'idle',
  className,
  children,
}: {
  width?: PageFrameWidth;
  height?: PageFrameHeight;
  effect?: BackgroundEffectKind;
  effectIntensity?: EffectIntensity;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <div
      className={cn(
        'relative isolate flex w-full items-start justify-center bg-canvas px-4 py-8 md:px-8',
        height === 'screen' ? 'h-dvh overflow-hidden' : 'min-h-screen'
      )}
    >
      <BackgroundEffect effect={effect} intensity={effectIntensity} />
      <div
        data-page-frame
        className={cn(
          'flex w-full flex-col bg-canvas',
          WIDTH[width],
          height === 'screen' && 'max-h-full overflow-hidden',
          className
        )}
      >
        {children}
      </div>
    </div>
  );
}
