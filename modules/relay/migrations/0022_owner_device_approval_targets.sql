-- Explicit recipient binding for NEW owner-device-origin assignments only.
-- Existing app_requests rows and legacy peer authority remain unchanged.
CREATE TABLE IF NOT EXISTS owner_device_approval_targets (
 assignment TEXT PRIMARY KEY,
 device TEXT NOT NULL,
 viewer TEXT NOT NULL,
 pk TEXT NOT NULL
);
