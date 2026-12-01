-- Local development only. Fictional employees 9001-9006 (no real people, no production rows).
-- Fixed dates (22-29 Nov 2026) and fixed IDs: running it again inserts nothing new.
-- Kind: P present, WO weekly off, A absent, H holiday, MI missed in-punch, MO missed out-punch.
-- 1900-01-01 00:00:00 = "no punch", exactly like the live system.
SET NOCOUNT ON;
USE attendance_test;
DECLARE @none nvarchar(19) = N'1900-01-01 00:00:00';
DECLARE @rows TABLE (Id int, Dt date, Emp int, InT nvarchar(255), InDev nvarchar(255),
                     OutT nvarchar(255), OutDev nvarchar(255), Kind nvarchar(2), Note nvarchar(255));
INSERT INTO @rows VALUES
-- Sun 22 Nov: weekly off (9006: NULL times)
(10001,'2026-11-22',9001,@none,NULL,@none,NULL,'WO',NULL),
(10002,'2026-11-22',9002,@none,NULL,@none,NULL,'WO',NULL),
(10003,'2026-11-22',9003,@none,NULL,@none,NULL,'WO',NULL),
(10004,'2026-11-22',9004,@none,NULL,@none,NULL,'WO',NULL),
(10005,'2026-11-22',9005,@none,NULL,@none,NULL,'WO',NULL),
(10006,'2026-11-22',9006,NULL,NULL,NULL,NULL,'WO','NULL times'),
-- Mon 23 Nov: normal day, 9003 late, 9006 not mapped in Odoo
(10007,'2026-11-23',9001,'2026-11-23 09:02:11','Device 1','2026-11-23 18:05:40','Device 2','P',NULL),
(10008,'2026-11-23',9002,'2026-11-23 09:10:05','Device 1','2026-11-23 18:00:12','Device 2','P',NULL),
(10009,'2026-11-23',9003,'2026-11-23 09:47:30','Device 1','2026-11-23 18:20:00','Device 2','P','late arrival'),
(10010,'2026-11-23',9004,'2026-11-23 08:55:00','Device 1','2026-11-23 17:58:45','Device 1','P',NULL),
(10011,'2026-11-23',9005,'2026-11-23 09:00:30','Device 1','2026-11-23 18:01:00','SE','P',NULL),
(10012,'2026-11-23',9006,'2026-11-23 09:00:00','Device 1','2026-11-23 18:00:00','Device 2','P','unmapped employee'),
-- Tue 24 Nov: 9002 absent, 9003 early departure, 9005 missed in-punch
(10013,'2026-11-24',9001,'2026-11-24 09:05:00','Device 1','2026-11-24 18:10:00','Device 2','P',NULL),
(10014,'2026-11-24',9002,@none,NULL,@none,NULL,'A',NULL),
(10015,'2026-11-24',9003,'2026-11-24 09:05:20','Device 1','2026-11-24 16:20:00','Device 2','P','early departure'),
(10016,'2026-11-24',9004,'2026-11-24 09:01:00','Device 1','2026-11-24 18:03:00','Device 1','P',NULL),
(10017,'2026-11-24',9005,@none,NULL,'2026-11-24 18:02:00','Device 2','MI','missing check-in'),
(10018,'2026-11-24',9006,'2026-11-24 09:00:00','Device 1','2026-11-24 18:00:00','Device 2','P','unmapped employee'),
-- Wed 25 Nov: holiday
(10019,'2026-11-25',9001,@none,NULL,@none,NULL,'H',NULL),
(10020,'2026-11-25',9002,@none,NULL,@none,NULL,'H',NULL),
(10021,'2026-11-25',9003,@none,NULL,@none,NULL,'H',NULL),
(10022,'2026-11-25',9004,@none,NULL,@none,NULL,'H',NULL),
(10023,'2026-11-25',9005,@none,NULL,@none,NULL,'H',NULL),
(10024,'2026-11-25',9006,@none,NULL,@none,NULL,'H',NULL),
-- Thu 26 Nov: 9003 invalid date, 9004 check-in on the previous day
(10025,'2026-11-26',9001,'2026-11-26 09:00:00','Device 1','2026-11-26 18:00:00','Device 2','P',NULL),
(10026,'2026-11-26',9002,'2026-11-26 09:12:00','Device 1','2026-11-26 18:06:00','Device 2','P',NULL),
(10027,'2026-11-26',9003,'2026-11-31 09:00:00','Device 1','2026-11-26 18:00:00','Device 2','P','invalid date'),
(10028,'2026-11-26',9004,'2026-11-25 20:35:10','Device 1','2026-11-26 18:10:00','Device 1','P','check-in before AttendanceDate'),
(10029,'2026-11-26',9005,'2026-11-26 08:58:00','Device 1','2026-11-26 18:00:00','Device 2','P',NULL),
(10030,'2026-11-26',9006,'2026-11-26 09:00:00','Device 1','2026-11-26 18:00:00','Device 2','P','unmapped employee'),
-- Fri 27 Nov: normal day
(10031,'2026-11-27',9001,'2026-11-27 09:03:00','Device 1','2026-11-27 18:02:00','Device 2','P',NULL),
(10032,'2026-11-27',9002,'2026-11-27 09:08:00','Device 1','2026-11-27 18:00:00','Device 2','P',NULL),
(10033,'2026-11-27',9003,'2026-11-27 09:14:00','Device 1','2026-11-27 18:15:00','Device 2','P',NULL),
(10034,'2026-11-27',9004,'2026-11-27 08:59:00','Device 1','2026-11-27 18:01:00','Device 1','P',NULL),
(10035,'2026-11-27',9005,'2026-11-27 09:00:00','Device 1','2026-11-27 17:59:00','Device 2','P',NULL),
-- Sat 28 Nov: 9001 missed out-punch, 9002 short day, others absent
(10036,'2026-11-28',9001,'2026-11-28 09:30:00','Device 1',@none,NULL,'MO','missing check-out'),
(10037,'2026-11-28',9002,'2026-11-28 09:00:00','Device 1','2026-11-28 13:00:00','Device 2','P','early departure'),
(10038,'2026-11-28',9003,@none,NULL,@none,NULL,'A',NULL),
(10039,'2026-11-28',9004,@none,NULL,@none,NULL,'A',NULL),
(10040,'2026-11-28',9005,@none,NULL,@none,NULL,'A',NULL),
-- Sun 29 Nov: weekly off
(10041,'2026-11-29',9001,@none,NULL,@none,NULL,'WO',NULL),
(10042,'2026-11-29',9002,@none,NULL,@none,NULL,'WO',NULL),
(10043,'2026-11-29',9003,@none,NULL,@none,NULL,'WO',NULL),
(10044,'2026-11-29',9004,@none,NULL,@none,NULL,'WO',NULL),
(10045,'2026-11-29',9005,@none,NULL,@none,NULL,'WO',NULL);

INSERT INTO dbo.attendanceLogs (
    AttendanceLogId, AttendanceDate, EmployeeId, InTime, InDeviceId, OutTime, OutDeviceId,
    Duration, LateBy, EarlyBy, IsOnLeave, WeeklyOff, Holiday, PunchRecords, ShiftId, Present, Absent,
    Status, StatusCode, IsonSpecialOff, OverTime, OverTimeE, MissedOutPunch, MissedInPunch, Remarks)
SELECT r.Id, CAST(r.Dt AS datetime), r.Emp, r.InT, r.InDev, r.OutT, r.OutDev,
    CASE WHEN r.Kind = 'P' THEN ISNULL(DATEDIFF(minute, TRY_CONVERT(datetime, r.InT, 120), TRY_CONVERT(datetime, r.OutT, 120)), 0) ELSE 0 END,
    0, 0, 0,
    CASE WHEN r.Kind = 'WO' THEN 1 ELSE 0 END,
    CASE WHEN r.Kind = 'H' THEN 1 ELSE 0 END,
    CASE WHEN r.Kind IN ('P', 'MI', 'MO') THEN
        CONCAT(CASE WHEN r.Kind <> 'MI' THEN CONCAT(SUBSTRING(r.InT, 12, 5), ':in(', r.InDev, '),') END,
               CASE WHEN r.Kind <> 'MO' THEN CONCAT(SUBSTRING(r.OutT, 12, 5), ':out(', r.OutDev, '),') END)
    ELSE N'' END,
    5,
    CASE WHEN r.Kind IN ('P', 'MI', 'MO') THEN 1 ELSE 0 END,
    CASE WHEN r.Kind = 'A' THEN 1 ELSE 0 END,
    CASE r.Kind WHEN 'WO' THEN N'WeeklyOff' WHEN 'A' THEN N'Absent' WHEN 'H' THEN N'Holiday' ELSE N'Present' END,
    CASE r.Kind WHEN 'WO' THEN N'WO' WHEN 'A' THEN N'A' WHEN 'H' THEN N'H' ELSE N'P' END,
    0, 0, 0,
    CASE WHEN r.Kind = 'MO' THEN 1 ELSE 0 END,
    CASE WHEN r.Kind = 'MI' THEN 1 ELSE 0 END,
    r.Note
FROM @rows r
WHERE NOT EXISTS (SELECT 1 FROM dbo.attendanceLogs a WHERE a.AttendanceLogId = r.Id);
SELECT @@ROWCOUNT AS inserted;
