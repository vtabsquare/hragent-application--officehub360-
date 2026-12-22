// featureFlags.js - switches for the Dec-2026 enhancements (18 plan, P0).
// Set a value to false to hide that feature again. Nothing is deleted when a switch is off.
export const FEATURES = {
  CLIENTS_SECTION: false,          // P2 - Clients hidden until further notice
  PROJECT_CATEGORIES: true,        // P6 - Real-Time vs Internal projects
  HOLIDAY_BULK_UPLOAD: true,       // P8 - CSV / Excel / image holiday upload
  CALENDAR_TASK_INDICATORS: true,  // P9 - task marks on My Attendance
  // version 1.2 (22 plan)
  BULK_ASSIGN: true,               // bulk add contributors, bulk assign tasks
  DAILY_MEETINGS: true,            // recurring meetings; when false also set DAILY_MEETINGS=off on the server
  DAILY_CHECKLISTS: true,          // day-to-day checklists in Internal Works
  TIME_SUMMARY: true,              // Tasks vs. Meetings: Time Summary page and My Timesheet strip
};

export const isEnabled = (key) => FEATURES[key] !== false;
