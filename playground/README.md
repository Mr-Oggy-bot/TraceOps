# Interactive playground

This static React and TypeScript workspace replays two recorded synthetic investigations. No API or model runs here. The full [Docker application](../docs/DEMO.md) runs the actual investigation. The application UI uses authenticated sessions, so this explorer reads published artifacts in isolation instead of mounting the operational UI.

## Local checks

Use Node 24.19.0 and Python 3.12 on PATH. From this directory run

```sh
npm ci
npx playwright install chromium
npm run build
npm test
npm run preview
```

Open [the preview](http://localhost:4173/TraceOps/) or use `npm run dev` for editing. Stop the preview before starting a new one. Use `node capture.mjs` against the running preview to record six viewports under the sibling play-evidence directory. Set TARGET to the deployed URL including its trailing slash to run the browser suite or captures there.

## Update a recording

1. Review [scenario inputs](../scripts/scenario.py) and [Markdown exports](../docs/examples/). The generator parses JSON before decoding literal escapes. The dataset-wide ingestion count includes rows outside the selected incident. Only the matching fixture rows within each query window enter the viewer. Four of twelve logs appear as sampled records and two are quoted. The second incident has no matching logs.
2. Review any changed exports for sensitive material, identity and display encoding before updating the SHA-256 pins. Update fixture checks, affected labels, replay explanations and tests together. Never copy runtime volumes or environment files. The recorded timeline is a subset of the incident, while the two service lanes show the matching fixture logs. Replay order and pacing are educational. Print uses browser formatting.
3. Rebuild and rerun the checks. Review desktop and mobile captures and refresh preview.png from an actual 1440px capture when needed. The build copies the original Markdown and license notices into the static bundle. The SVG brand is original. React and Lucide retain their upstream licenses.
4. Open a PR to master. The Pages workflow builds and tests PRs, and publishes only dist on relevant master updates or manual dispatch from master. Verify the [deployed site](https://mr-oggy-bot.github.io/TraceOps/) including fragment links, reports and the Network panel.
