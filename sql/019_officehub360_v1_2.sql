-- File: sql/019_officehub360_v1_2.sql  (section 5 of 22_OFFICEHUB360_V1_2_FINAL_IMPLEMENTATION_PLAN.md)
-- =====================================================================
-- OfficeHub360 v1.2  -  run AFTER sql/018 and BEFORE deploying the v1.2 code.
-- Safe to re-run. Only adds or widens: no DROP TABLE, DROP COLUMN or DELETE.
-- =====================================================================
-- Run these two checks first (they only read):
--   SELECT table_name, column_name, data_type, character_maximum_length, numeric_precision, numeric_scale
--     FROM information_schema.columns
--    WHERE (table_name, column_name) IN (('crc6f_hr_taskdetailses','crc6f_assignedto'),
--                                        ('crc6f_hr_timesheetlogs','crc6f_hoursworked'));
--   SELECT conname FROM pg_constraint WHERE conname = 'fk_task_assignee';
-- If fk_task_assignee is still there, a task can't hold two people: back up, then drop it by hand.
BEGIN;

-- ---------- A: Multi-assignee tasks ----------
ALTER TABLE crc6f_hr_taskdetailses
  ALTER COLUMN crc6f_assignedto TYPE TEXT;

-- ---------- Internal Works category mode (standard | recurring | checklist) ----------
ALTER TABLE crc6f_hr_projectheaders
  ADD COLUMN IF NOT EXISTS crc6f_internalmode VARCHAR(20) NOT NULL DEFAULT 'standard';
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_project_internalmode') THEN
    ALTER TABLE crc6f_hr_projectheaders ADD CONSTRAINT chk_project_internalmode
      CHECK (crc6f_internalmode IN ('standard', 'recurring', 'checklist'));
  END IF;
END $$;

-- ---------- C: Differentiate meetings vs tasks & store precise short durations ----------
ALTER TABLE crc6f_hr_timesheetlogs
  ALTER COLUMN crc6f_hoursworked TYPE NUMERIC(8,4),
  ADD COLUMN IF NOT EXISTS crc6f_entrykind VARCHAR(20) NOT NULL DEFAULT 'task',
  ADD COLUMN IF NOT EXISTS crc6f_meetingid UUID,
  -- already used by the app but missing from supabase_schema.sql; does nothing when they exist
  ADD COLUMN IF NOT EXISTS crc6f_taskguid VARCHAR(100),
  ADD COLUMN IF NOT EXISTS crc6f_billingtype VARCHAR(50),
  ADD COLUMN IF NOT EXISTS crc6f_approvalstatus VARCHAR(50);

CREATE INDEX IF NOT EXISTS idx_timesheetlogs_kind_date
  ON crc6f_hr_timesheetlogs(crc6f_entrykind, crc6f_workdate);

-- ---------- B1: Daily recurring meetings (separate from tasks) ----------
CREATE TABLE IF NOT EXISTS crc6f_meetings (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  code VARCHAR(20) UNIQUE NOT NULL,                   -- MTG001, stored as timesheet task ID
  project_id VARCHAR(50) REFERENCES crc6f_hr_projectheaders(crc6f_projectid),
  name VARCHAR(200) NOT NULL,
  start_time TIME NOT NULL,
  planned_minutes INTEGER NOT NULL DEFAULT 30,
  auto_start BOOLEAN NOT NULL DEFAULT TRUE,
  weekdays SMALLINT[] NOT NULL DEFAULT '{1,2,3,4,5,6}', -- 1 = Monday .. 7 = Sunday
  skip_holidays BOOLEAN NOT NULL DEFAULT TRUE,
  attendees TEXT[],                                    -- NULL/empty = all active employees
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_by VARCHAR(50),
  created_at TIMESTAMPTZ DEFAULT now(),
  updated_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS crc6f_meeting_days (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  meeting_id UUID NOT NULL REFERENCES crc6f_meetings(id),
  meeting_date DATE NOT NULL,
  name VARCHAR(200) NOT NULL,                          -- snapshot so history never changes
  start_time TIME NOT NULL,                            -- snapshot
  planned_minutes INTEGER NOT NULL DEFAULT 30,         -- snapshot
  UNIQUE (meeting_id, meeting_date)
);

CREATE TABLE IF NOT EXISTS crc6f_meeting_sessions (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  meeting_day_id UUID NOT NULL REFERENCES crc6f_meeting_days(id),
  employee_id VARCHAR(50) NOT NULL,
  started_at TIMESTAMPTZ NOT NULL,
  planned_end_at TIMESTAMPTZ,                          -- updated when user extends (+5 / +10 min)
  ended_at TIMESTAMPTZ,
  extend_prompted_for TIMESTAMPTZ,                     -- prevents duplicate agent alerts per cycle
  auto_started BOOLEAN NOT NULL DEFAULT FALSE,
  timesheet_saved BOOLEAN NOT NULL DEFAULT FALSE       -- supports safe retry if log write fails
);

-- At most one running meeting per employee at a time
CREATE UNIQUE INDEX IF NOT EXISTS uq_meeting_running
  ON crc6f_meeting_sessions(employee_id) WHERE ended_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_meeting_sessions_day
  ON crc6f_meeting_sessions(meeting_day_id);
CREATE INDEX IF NOT EXISTS idx_meeting_sessions_emp
  ON crc6f_meeting_sessions(employee_id, started_at);

ALTER TABLE crc6f_meetings         ENABLE ROW LEVEL SECURITY;
ALTER TABLE crc6f_meeting_days     ENABLE ROW LEVEL SECURITY;
ALTER TABLE crc6f_meeting_sessions ENABLE ROW LEVEL SECURITY;

-- ---------- B2: Day-to-day checklists (no timer, hidden from My Tasks) ----------
CREATE TABLE IF NOT EXISTS crc6f_checklist_items (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  project_id VARCHAR(50) NOT NULL REFERENCES crc6f_hr_projectheaders(crc6f_projectid) ON DELETE CASCADE,
  title VARCHAR(250) NOT NULL,
  weekdays SMALLINT[] NOT NULL DEFAULT '{1,2,3,4,5,6}',
  skip_holidays BOOLEAN NOT NULL DEFAULT TRUE,
  assignees TEXT[],                                    -- NULL/empty = all active employees
  reminder_time TIME DEFAULT '17:30',                  -- IST alert if unchecked
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  sort_order INTEGER NOT NULL DEFAULT 0,
  created_by VARCHAR(50),
  created_at TIMESTAMPTZ DEFAULT now(),
  updated_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS crc6f_checklist_completions (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  item_id UUID NOT NULL REFERENCES crc6f_checklist_items(id) ON DELETE CASCADE,
  employee_id VARCHAR(50) NOT NULL,
  check_date DATE NOT NULL,
  completed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (item_id, employee_id, check_date)
);

CREATE INDEX IF NOT EXISTS idx_checklist_items_project
  ON crc6f_checklist_items(project_id);
CREATE INDEX IF NOT EXISTS idx_checklist_completions_date
  ON crc6f_checklist_completions(check_date, employee_id);

ALTER TABLE crc6f_checklist_items       ENABLE ROW LEVEL SECURITY;
ALTER TABLE crc6f_checklist_completions ENABLE ROW LEVEL SECURITY;

-- ---------- Hidden internal project for meeting timesheet entries ----------
INSERT INTO crc6f_hr_projectheaders
  (crc6f_projectid, crc6f_projectname, crc6f_projectstatus, crc6f_projectcategory, crc6f_internalmode)
SELECT 'INT-MEETINGS', 'Daily Meetings', 'Active', 'internal', 'recurring'
WHERE NOT EXISTS (SELECT 1 FROM crc6f_hr_projectheaders WHERE crc6f_projectid = 'INT-MEETINGS');

-- ---------- Seed the 3 daily meetings ----------
INSERT INTO crc6f_meetings (code, project_id, name, start_time, planned_minutes, auto_start) VALUES
  ('MTG001', 'INT-MEETINGS', '11:00 AM meeting', '11:00', 30, TRUE),
  ('MTG002', 'INT-MEETINGS', '3:00 PM meeting',  '15:00', 30, TRUE),
  ('MTG003', 'INT-MEETINGS', '6:00 PM meeting',  '18:00', 30, TRUE)
ON CONFLICT (code) DO NOTHING;

COMMIT;

-- After running, check:
--   SELECT code, name, start_time, planned_minutes, is_active FROM crc6f_meetings ORDER BY start_time;   -- 3 rows
--   SELECT crc6f_projectid, crc6f_internalmode FROM crc6f_hr_projectheaders WHERE crc6f_projectid = 'INT-MEETINGS';
