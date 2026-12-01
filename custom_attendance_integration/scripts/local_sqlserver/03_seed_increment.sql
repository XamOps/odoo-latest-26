-- Local development only: a later day for the incremental (watermark) test. Idempotent.
SET NOCOUNT ON;
USE attendance_test;
DECLARE @rows TABLE (Id int, Emp int, InT nvarchar(255), OutT nvarchar(255));
INSERT INTO @rows VALUES
(10046, 9001, '2026-11-30 09:01:00', '2026-11-30 18:02:00'),
(10047, 9002, '2026-11-30 09:06:00', '2026-11-30 18:00:00'),
(10048, 9003, '2026-11-30 09:20:00', '2026-11-30 18:05:00'),
(10049, 9004, '2026-11-30 08:57:00', '2026-11-30 18:00:00'),
(10050, 9005, '2026-11-30 09:00:00', '2026-11-30 18:10:00');

INSERT INTO dbo.attendanceLogs (
    AttendanceLogId, AttendanceDate, EmployeeId, InTime, InDeviceId, OutTime, OutDeviceId,
    Duration, LateBy, EarlyBy, IsOnLeave, WeeklyOff, Holiday, PunchRecords, ShiftId, Present, Absent,
    Status, StatusCode, IsonSpecialOff, OverTime, OverTimeE, MissedOutPunch, MissedInPunch)
SELECT r.Id, CAST('2026-11-30' AS datetime), r.Emp, r.InT, N'Device 1', r.OutT, N'Device 2',
    DATEDIFF(minute, CONVERT(datetime, r.InT, 120), CONVERT(datetime, r.OutT, 120)), 0, 0, 0, 0, 0,
    CONCAT(SUBSTRING(r.InT, 12, 5), ':in(Device 1),', SUBSTRING(r.OutT, 12, 5), ':out(Device 2),'),
    5, 1, 0, N'Present', N'P', 0, 0, 0, 0, 0
FROM @rows r
WHERE NOT EXISTS (SELECT 1 FROM dbo.attendanceLogs a WHERE a.AttendanceLogId = r.Id);
SELECT @@ROWCOUNT AS inserted;
