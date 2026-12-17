-- File: sql/018_officehub360_enhancements.sql  (copy of Appendix A in 18_OFFICEHUB360_ENHANCEMENTS_PLAN.md)
-- The app writes crc6f_lastcompensationcheck on every compensation change, so a re-run never resets those rows.
-- =====================================================================
-- OfficeHub360 Dec-2026 enhancements  ·  run BEFORE deploying the code
-- Safe to re-run. Adds things only: no DROP / RENAME of existing data.
-- =====================================================================
BEGIN;

-- ---------- A1. Permission compensation tracking (P1) ----------
ALTER TABLE crc6f_permissions
  ADD COLUMN IF NOT EXISTS crc6f_compensatedhours     NUMERIC(5,2) DEFAULT 0,
  ADD COLUMN IF NOT EXISTS crc6f_compensationstatus   VARCHAR(30)  DEFAULT 'pending',
  ADD COLUMN IF NOT EXISTS crc6f_compensationdeadline DATE,
  ADD COLUMN IF NOT EXISTS crc6f_lastcompensationcheck TIMESTAMPTZ;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_perm_comp_status') THEN
    ALTER TABLE crc6f_permissions ADD CONSTRAINT chk_perm_comp_status
      CHECK (crc6f_compensationstatus IN ('not_required','pending','partial','completed','overdue','cancelled'));
  END IF;
END $$;

-- Backfill (never stores 'overdue'; that is computed at read time)
UPDATE crc6f_permissions SET
  crc6f_compensationdeadline = COALESCE(crc6f_compensationdeadline,
        CASE WHEN crc6f_compensationmode = 'today' THEN crc6f_date ELSE crc6f_makeupdate END),
  crc6f_compensatedhours = CASE WHEN crc6f_compensated THEN crc6f_compensationhours
                                ELSE COALESCE(crc6f_compensatedhours,0) END,
  crc6f_compensationstatus = CASE
        WHEN crc6f_status ILIKE 'cancel%' OR crc6f_status ILIKE 'reject%' THEN 'cancelled'
        WHEN COALESCE(crc6f_compensationmode,'none') = 'none'
             OR COALESCE(crc6f_compensationhours,0) <= 0                 THEN 'not_required'
        WHEN crc6f_compensated                                            THEN 'completed'
        ELSE 'pending' END
WHERE crc6f_lastcompensationcheck IS NULL;

CREATE INDEX IF NOT EXISTS idx_crc6f_permissions_compstatus   ON crc6f_permissions(crc6f_compensationstatus);
CREATE INDEX IF NOT EXISTS idx_crc6f_permissions_compdeadline ON crc6f_permissions(crc6f_compensationdeadline);

CREATE TABLE IF NOT EXISTS crc6f_permission_compensation_log (
  id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  permission_id   UUID NOT NULL REFERENCES crc6f_permissions(crc6f_permissionid) ON DELETE CASCADE,
  employee_id     VARCHAR(50) NOT NULL,
  event_type      VARCHAR(30) NOT NULL
                  CHECK (event_type IN ('auto_checkout','scheduler','admin_correction','recalculate')),
  hours_credited  NUMERIC(5,2) DEFAULT 0,
  before_json     JSONB,
  after_json      JSONB,
  reason          TEXT,
  performed_by    VARCHAR(50),
  created_at      TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_perm_comp_log_perm ON crc6f_permission_compensation_log(permission_id);
CREATE INDEX IF NOT EXISTS idx_perm_comp_log_emp  ON crc6f_permission_compensation_log(employee_id);
ALTER TABLE crc6f_permission_compensation_log ENABLE ROW LEVEL SECURITY;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename='crc6f_permission_compensation_log'
                 AND policyname='Allow full access to crc6f_permission_compensation_log') THEN
    CREATE POLICY "Allow full access to crc6f_permission_compensation_log"
      ON crc6f_permission_compensation_log FOR ALL USING (true);
  END IF;
END $$;

-- ---------- A2. Inactive employees (P3) ----------
-- crc6f_table12s.crc6f_activeflag already exists (+ index). Normalise NULLs to active.
UPDATE crc6f_table12s SET crc6f_activeflag = TRUE WHERE crc6f_activeflag IS NULL;

-- ---------- A3. Projects: category, task dates, versions (P6/P7) ----------
ALTER TABLE crc6f_hr_projectheaders
  ADD COLUMN IF NOT EXISTS crc6f_projectcategory VARCHAR(20) NOT NULL DEFAULT 'realtime';
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_project_category') THEN
    ALTER TABLE crc6f_hr_projectheaders ADD CONSTRAINT chk_project_category
      CHECK (crc6f_projectcategory IN ('realtime','internal'));
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_projectheaders_category ON crc6f_hr_projectheaders(crc6f_projectcategory);

ALTER TABLE crc6f_hr_taskdetailses
  ADD COLUMN IF NOT EXISTS crc6f_startdate       DATE,
  ADD COLUMN IF NOT EXISTS crc6f_completedon     TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS crc6f_projectcategory VARCHAR(20),
  ADD COLUMN IF NOT EXISTS crc6f_versionid       VARCHAR(50);

UPDATE crc6f_hr_taskdetailses t SET crc6f_projectcategory = p.crc6f_projectcategory
FROM crc6f_hr_projectheaders p
WHERE t.crc6f_projectid = p.crc6f_projectid AND t.crc6f_projectcategory IS NULL;

UPDATE crc6f_hr_taskdetailses
SET crc6f_completedon = COALESCE(updated_at, created_at)
WHERE crc6f_completedon IS NULL
  AND lower(crc6f_taskstatus) IN ('done','completed','complete','closed');

CREATE OR REPLACE FUNCTION trg_task_completedon() RETURNS trigger AS $$
BEGIN
  IF lower(COALESCE(NEW.crc6f_taskstatus,'')) IN ('done','completed','complete','closed') THEN
    IF NEW.crc6f_completedon IS NULL THEN NEW.crc6f_completedon := CURRENT_TIMESTAMP; END IF;
  ELSE
    NEW.crc6f_completedon := NULL;
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS task_completedon ON crc6f_hr_taskdetailses;
CREATE TRIGGER task_completedon BEFORE INSERT OR UPDATE OF crc6f_taskstatus
  ON crc6f_hr_taskdetailses FOR EACH ROW EXECUTE FUNCTION trg_task_completedon();

CREATE INDEX IF NOT EXISTS idx_tasks_assignee_due   ON crc6f_hr_taskdetailses(crc6f_assignedto, crc6f_duedate);
CREATE INDEX IF NOT EXISTS idx_tasks_completedon    ON crc6f_hr_taskdetailses(crc6f_completedon);
CREATE INDEX IF NOT EXISTS idx_tasks_category       ON crc6f_hr_taskdetailses(crc6f_projectcategory);

CREATE TABLE IF NOT EXISTS crc6f_hr_projectversions (
  crc6f_hr_projectversionid UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  crc6f_versionid   VARCHAR(50) UNIQUE NOT NULL,
  crc6f_projectid   VARCHAR(50) NOT NULL REFERENCES crc6f_hr_projectheaders(crc6f_projectid) ON DELETE CASCADE,
  crc6f_versionname VARCHAR(200) NOT NULL,
  crc6f_sectiontype VARCHAR(20) NOT NULL DEFAULT 'next'
                    CHECK (crc6f_sectiontype IN ('current','next','closed')),
  crc6f_sortorder   INTEGER DEFAULT 0,
  created_by        VARCHAR(50),
  metadata          JSONB,
  created_at        TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  updated_at        TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_projectversions_project ON crc6f_hr_projectversions(crc6f_projectid);
ALTER TABLE crc6f_hr_projectversions ENABLE ROW LEVEL SECURITY;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename='crc6f_hr_projectversions'
                 AND policyname='Allow full access to crc6f_hr_projectversions') THEN
    CREATE POLICY "Allow full access to crc6f_hr_projectversions"
      ON crc6f_hr_projectversions FOR ALL USING (true);
  END IF;
END $$;
DROP TRIGGER IF EXISTS update_crc6f_hr_projectversions_updated_at ON crc6f_hr_projectversions;
CREATE TRIGGER update_crc6f_hr_projectversions_updated_at
  BEFORE UPDATE ON crc6f_hr_projectversions FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- ---------- A1b. Agents read-only role: the two new permission columns (only if that role exists) ----------
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agents_readonly') THEN
    GRANT SELECT (crc6f_compensatedhours, crc6f_compensationstatus) ON public.crc6f_permissions TO agents_readonly;
  END IF;
END $$;

-- ---------- A4. Holidays (P8) ----------
ALTER TABLE crc6f_hr_holidayses
  ADD COLUMN IF NOT EXISTS crc6f_holidaytype   VARCHAR(30) DEFAULT 'public',
  ADD COLUMN IF NOT EXISTS crc6f_location      VARCHAR(100) DEFAULT 'All',
  ADD COLUMN IF NOT EXISTS crc6f_iconkey       VARCHAR(40),
  ADD COLUMN IF NOT EXISTS crc6f_source        VARCHAR(20) DEFAULT 'manual',
  ADD COLUMN IF NOT EXISTS crc6f_uploadbatchid VARCHAR(50);
UPDATE crc6f_hr_holidayses SET crc6f_year = EXTRACT(YEAR FROM crc6f_date)::int WHERE crc6f_year IS NULL;

CREATE TABLE IF NOT EXISTS crc6f_holiday_upload_batches (
  batch_id      VARCHAR(50) PRIMARY KEY,
  uploaded_by   VARCHAR(50),
  source_type   VARCHAR(20) CHECK (source_type IN ('csv','excel','image','pdf')),
  file_name     VARCHAR(255),
  rows_total    INTEGER DEFAULT 0,
  rows_created  INTEGER DEFAULT 0,
  rows_updated  INTEGER DEFAULT 0,
  rows_skipped  INTEGER DEFAULT 0,
  created_at    TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
ALTER TABLE crc6f_holiday_upload_batches ENABLE ROW LEVEL SECURITY;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename='crc6f_holiday_upload_batches'
                 AND policyname='Allow full access to crc6f_holiday_upload_batches') THEN
    CREATE POLICY "Allow full access to crc6f_holiday_upload_batches"
      ON crc6f_holiday_upload_batches FOR ALL USING (true);
  END IF;
END $$;

COMMIT;

-- ---------- A4 (OPTIONAL) location-specific holidays on the same date ----------
-- Run ONLY if different locations need different holidays on the same day.
-- ALTER TABLE crc6f_hr_holidayses DROP CONSTRAINT IF EXISTS uq_holiday_date;
-- ALTER TABLE crc6f_hr_holidayses ADD CONSTRAINT uq_holiday_date_location UNIQUE (crc6f_date, crc6f_location);

-- ---------- Verification queries ----------
-- SELECT crc6f_compensationstatus, count(*) FROM crc6f_permissions GROUP BY 1;
-- SELECT crc6f_projectcategory, count(*) FROM crc6f_hr_projectheaders GROUP BY 1;
-- SELECT count(*) FILTER (WHERE crc6f_completedon IS NOT NULL) AS completed_tasks FROM crc6f_hr_taskdetailses;
-- SELECT crc6f_holidaytype, crc6f_location, count(*) FROM crc6f_hr_holidayses GROUP BY 1,2;
