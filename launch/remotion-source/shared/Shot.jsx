// Shared placeholder renderer for the 2.0 launch cuts (bd_2026-11-13-s20-launch-remotion).
// Every frame is a labeled fixture/mock: the PLACEHOLDER watermark and the class
// chip are painted until the final capture (launch-capture) supplies real footage.
import React from 'react';
import {AbsoluteFill, Img, staticFile} from 'remotion';

const SANS = 'DejaVu Sans, Helvetica, Arial, sans-serif';
const MONO = 'DejaVu Sans Mono, Menlo, monospace';

export const Chip = ({cls, text}) => (
  <div style={{
    position: 'absolute', top: 28, right: 28, padding: '8px 16px',
    borderRadius: 999, fontFamily: SANS, fontSize: 24, color: '#0d1117',
    background: cls === 'offline' ? '#3fbf6f' : '#d99a2b',
  }}>{text}</div>
);

export const Watermark = () => (
  <div style={{
    position: 'absolute', top: '46%', left: 0, right: 0, textAlign: 'center',
    fontFamily: SANS, fontSize: 46, letterSpacing: 2,
    color: 'rgba(234,238,245,0.16)', transform: 'rotate(-14deg)',
  }}>PLACEHOLDER — FIXTURE/MOCK, NOT FINAL CAPTURE</div>
);

export const SceneHead = ({scene}) => (
  <div style={{
    position: 'absolute', top: 28, left: 32, fontFamily: MONO, fontSize: 26,
    color: '#9fb0c3',
  }}>{scene}</div>
);

export const CaptionBar = ({caption, vo}) => (
  <AbsoluteFill style={{justifyContent: 'flex-end'}}>
    <div style={{padding: '18px 32px', background: 'rgba(6,8,11,0.88)'}}>
      <div style={{fontFamily: MONO, fontSize: 30, color: '#e8eef5'}}>{caption}</div>
      <div style={{fontFamily: SANS, fontSize: 24, color: '#a8b4c2', marginTop: 10}}>{vo}</div>
    </div>
  </AbsoluteFill>
);

// kind=terminal: terminal plate ground; kind=ui: bare UI plate with mock blocks;
// kind=endcard: endcard plate with the approved pointer text + L12 box.
export const Shot = ({shot, data, endcard, l12, plate}) => (
  <AbsoluteFill style={{backgroundColor: '#0d1117'}}>
    <Img src={staticFile(plate)} style={{position: 'absolute', width: '100%', height: '100%', objectFit: 'cover'}} />
    <SceneHead scene={data.scene} />
    <Chip cls={data.cls} text={data.chip} />
    {data.kind === 'ui' ? (
      <div style={{position: 'absolute', top: 140, left: 120, right: 120, bottom: 160}}>
        <div style={{height: 46, background: '#151c28', borderRadius: 8, marginBottom: 18}} />
        <div style={{height: 220, background: '#121926', borderRadius: 12, border: '1px solid #1f2a3a', marginBottom: 18}} />
        <div style={{height: 46, width: '55%', background: '#151c28', borderRadius: 8}} />
      </div>
    ) : null}
    {data.kind === 'endcard' ? (
      <div style={{position: 'absolute', top: 170, left: 0, right: 0, textAlign: 'center'}}>
        <div style={{fontFamily: SANS, fontWeight: 700, fontSize: 72, color: '#f2f5f8'}}>{endcard.line1}</div>
        <div style={{fontFamily: MONO, fontSize: 40, color: '#7fd1a0', marginTop: 18}}>{endcard.line2}</div>
        <div style={{
          fontFamily: SANS, fontSize: 21, color: '#93a1b1', margin: '44px 150px 0',
          textAlign: 'left', lineHeight: 1.5,
        }}>{l12}</div>
      </div>
    ) : null}
    {data.kind === 'terminal' ? (
      <pre style={{
        position: 'absolute', top: 150, left: 70, fontFamily: MONO, fontSize: 27,
        color: '#c9d4e0', whiteSpace: 'pre-wrap', margin: 0,
      }}>$ workflows status &lt;run_id&gt;</pre>
    ) : null}
    <Watermark />
    <CaptionBar caption={data.caption} vo={data.vo} />
  </AbsoluteFill>
);

export const plateFor = (kind) =>
  kind === 'endcard' ? 'plate-endcard.png' : 'plate-terminal.png';
