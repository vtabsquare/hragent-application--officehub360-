-- Additive migration for the Projects redesign (Phase Plan / Development / Testing / Deployment
-- per-task status columns, plus a Version "update date"). Nothing existing is altered:
-- crc6f_taskstatus keeps driving My Tasks / timer / timesheet exactly as it does today.

ALTER TABLE crc6f_hr_taskdetailses ADD COLUMN IF NOT EXISTS crc6f_phaseplan VARCHAR(50) DEFAULT 'Open';
ALTER TABLE crc6f_hr_taskdetailses ADD COLUMN IF NOT EXISTS crc6f_development VARCHAR(50) DEFAULT 'Open';
ALTER TABLE crc6f_hr_taskdetailses ADD COLUMN IF NOT EXISTS crc6f_testing VARCHAR(50) DEFAULT 'Open';
ALTER TABLE crc6f_hr_taskdetailses ADD COLUMN IF NOT EXISTS crc6f_deployment VARCHAR(50) DEFAULT 'Open';

ALTER TABLE crc6f_hr_projectdetailses ADD COLUMN IF NOT EXISTS crc6f_updatedate DATE;

NOTIFY pgrst, 'reload schema';
