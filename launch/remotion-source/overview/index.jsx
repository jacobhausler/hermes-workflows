// Overview cut (concise, <=45s) — bd_2026-11-13-s20-launch-remotion.
// Distinct source dir; shot table + caption strings ride shared/captions.json
// (byte-mirrored from launch/video-scripts/overview.md). Placeholder plates by
// design: launch-capture replaces them; scene ids/labels do not move.
import React from 'react';
import {registerRoot, Composition, Sequence} from 'remotion';
import {Shot, plateFor} from '../shared/Shot.jsx';
import TABLE from '../shared/captions.json';

const Endcard = ({data}) => (
  <Shot shot={data.shot} data={data} plate={plateFor(data.kind)}
        endcard={TABLE.endcard} l12={TABLE.l12_verbatim} />
);

const OverviewScene = ({data}) =>
  data.kind === 'endcard'
    ? <Endcard data={data} />
    : <Shot shot={data.shot} data={data} plate={plateFor(data.kind)}
            endcard={TABLE.endcard} l12={TABLE.l12_verbatim} />;

export const OverviewCut = () => (
  <>
    {TABLE.overview.map((s) => (
      <Sequence key={s.shot} from={s.start} durationInFrames={s.dur}>
        <OverviewScene data={s} />
      </Sequence>
    ))}
  </>
);

export const RemotionRoot = () => (
  <Composition id="OverviewCut" component={OverviewCut}
    durationInFrames={TABLE.overviewDurationInFrames}
    fps={TABLE.fps} width={TABLE.width} height={TABLE.height} />
);

registerRoot(RemotionRoot);
