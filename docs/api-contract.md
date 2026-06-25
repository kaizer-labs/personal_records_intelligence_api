# API Contract

## Current Endpoints

### `GET /health_check`

Returns service readiness metadata.

Example response:

```json
{
  "status": "ok",
  "service": "Personal Records Intelligence API",
  "version": "0.1.0",
  "environment": "development",
  "database": {
    "status": "ok",
    "engine": "duckdb",
    "version": "v1.x.x",
    "path": "/app/data/duckdb/app.duckdb",
    "table_count": 1
  }
}
```

### `POST /api/bookmarks/imports/preview`

Accepts a bookmark export HTML file and returns a folder-aware preview before any fetch or indexing work begins.

Query params:

- `max_bookmarks`: maximum number of bookmark items returned in the preview payload, between `1` and `1000`

Example response:

```json
{
  "source_filename": "bookmarks.html",
  "total_bookmark_count": 3,
  "preview_count": 2,
  "truncated": true,
  "folders": [
    {
      "name": "Bookmarks Bar",
      "path": ["Bookmarks Bar"],
      "depth": 1,
      "bookmark_count": 3
    },
    {
      "name": "System Design References",
      "path": ["Bookmarks Bar", "System Design References"],
      "depth": 2,
      "bookmark_count": 3
    }
  ],
  "bookmarks": [
    {
      "title": "Coinbase System Design Interview: The Complete Guide",
      "url": "https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
      "folder_path": ["Bookmarks Bar", "System Design References"],
      "add_date": "1770401738"
    }
  ]
}
```

## Near-Term Planned Endpoints

- `GET /`
- `GET /health_check`
- `GET /system/capabilities`
- `POST /ingestion/jobs`
- `GET /ingestion/jobs/{job_id}`
- `POST /query-runs`

## API Design Principles

- version routes once the surface expands beyond bootstrap endpoints
- keep health and readiness endpoints simple and dependency-light
- return structured payloads rather than plain strings
- prefer stable JSON keys over ad hoc response shapes
