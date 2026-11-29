// Operator walkthrough cut (gate / inspect / recover, ~2:15) —
// bd_2026-11-13-s20-launch-remotion. Distinct source dir from overview/;
// one shared caption table, per-shot credits per the scene registry.
import React from 'react';
import {registerRoot, Composition, Sequence} from 'remotion';
import {Shot, plateFor} from '../shared/Shot.jsx';
import TABLE from '../shared/captions.json';

const WalkScene = ({data}) => (
  <Shot shot={data.shot} data={data} plate={plateFor(data.kind)}
        endcard={TABLE.endcard} l12={TABLE.l12_verbatim} />
);

export const WalkthroughCut = () => (
  <>
    {TABLE.walkthrough.map((s) => (
      <Sequence key={s.shot} from={s.start} durationInFrames={s.dur}>
        <WalkScene data={s} />
      </Sequence>
    ))}
  </>
);

export const RemotionRoot = () => (
  <Composition id="WalkthroughCut" component={WalkthroughCut}
    durationInFrames={TABLE.walkthroughDurationInFrames}
    fps={TABLE.fps} width={TABLE.width} height={TABLE.height} />
);

registerRoot(RemotionRoot);
