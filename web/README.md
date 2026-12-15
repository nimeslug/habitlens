# HabitLens web UI

React + TypeScript + Vite. Talks to the FastAPI backend through the dev-server proxy
(`/api/...` → `http://127.0.0.1:8000/...`).

```powershell
npm install
npm run dev     # http://localhost:5173 (the API must be running on port 8000)
npm test        # unit tests (Vitest)
npm run lint    # oxlint
npm run build   # type-check and production build
```
