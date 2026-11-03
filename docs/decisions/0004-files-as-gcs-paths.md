# 0004 Store GCS object paths, sign on read
Status: accepted (git: "adds gcp files uploads and images", "fx images on production")

**Context.** Employee photos and documents live in Google Cloud Storage; signed URLs expire.

**Decision.** Persist only the object path (`employees.photo_path`, `employee_documents.gcs_path`); generate signed URLs
(60 min) or a CDN URL (`MEDIA_CDN_BASE_URL`) per response via `backend/services/storage_service.py`.

**Consequences.** No stale URLs, but list endpoints can sign per row (N+1 credential refresh on Cloud Run without a key
file). Legacy local-disk upload endpoints and `/uploads` still exist (debt).
