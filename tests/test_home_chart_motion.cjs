const fs=require('node:fs'),assert=require('node:assert/strict');
const css=fs.readFileSync('frontend-next/src/styles.css','utf8');
const chart=fs.readFileSync('frontend-next/src/components/home-daily-trend.tsx','utf8');
assert.match(chart,/<g clipPath=[^>]+>\s*\{areaPath&&<path[^>]+\/>\}\s*<path[^>]+\/>[\s\S]*?<g[^>]+home-year-point/,'all line segments and markers must share one reveal');
assert.match(css,/animation:home-trend-draw var\(--chart-duration\) linear both/);
assert.match(css,/@keyframes home-trend-draw\{from\{transform:scaleX\(0\)\}to\{transform:scaleX\(1\)\}\}/);
assert.match(css,/prefers-reduced-motion:reduce\)\{\s*\.home-year-svg\.playing \.home-trend-reveal\{animation:none\}/);
console.log('Homepage trend uses a linear reveal shared by disconnected segments and markers.');
