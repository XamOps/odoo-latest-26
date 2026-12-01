-- Local development only: database and attendanceLogs table matching the live SQL Server schema.
-- Column names, types and nullability come from the live INFORMATION_SCHEMA output. Unknown on the live
-- side and chosen here: nvarchar lengths (255; the provider reads them as text), the primary key on
-- AttendanceLogId (the provider relies on it being unique), and no IDENTITY (seed IDs are explicit).
-- Idempotent: safe to run again.
IF DB_ID(N'attendance_test') IS NULL
    CREATE DATABASE attendance_test;
GO
USE attendance_test;
GO
IF OBJECT_ID(N'dbo.attendanceLogs', N'U') IS NULL
CREATE TABLE dbo.attendanceLogs (
    AttendanceLogId     int            NOT NULL CONSTRAINT PK_attendanceLogs PRIMARY KEY,
    AttendanceDate      datetime       NOT NULL,
    EmployeeId          int            NOT NULL,
    InTime              nvarchar(255)  NULL,
    InDeviceId          nvarchar(255)  NULL,
    OutTime             nvarchar(255)  NULL,
    OutDeviceId         nvarchar(255)  NULL,
    Duration            float          NOT NULL,
    LateBy              int            NOT NULL,
    EarlyBy             int            NOT NULL,
    IsOnLeave           int            NOT NULL,
    LeaveType           nvarchar(255)  NULL,
    LeaveDuration       float          NULL,
    WeeklyOff           int            NOT NULL,
    Holiday             int            NOT NULL,
    LeaveRemarks        nvarchar(255)  NULL,
    PunchRecords        ntext          NOT NULL,
    ShiftId             int            NOT NULL,
    Present             float          NOT NULL,
    Absent              float          NOT NULL,
    Status              nvarchar(255)  NOT NULL,
    StatusCode          nvarchar(255)  NOT NULL,
    P1Status            nvarchar(255)  NULL,
    P2Status            nvarchar(255)  NULL,
    P3Status            nvarchar(255)  NULL,
    IsonSpecialOff      int            NOT NULL,
    SpecialOffType      nvarchar(255)  NULL,
    SpecialOffRemark    nvarchar(255)  NULL,
    SpecialOffDuration  int            NULL,
    OverTime            int            NOT NULL,
    OverTimeE           int            NOT NULL,
    MissedOutPunch      int            NOT NULL,
    Remarks             nvarchar(255)  NULL,
    MissedInPunch       int            NULL,
    C1                  nvarchar(255)  NULL,
    C2                  nvarchar(255)  NULL,
    C3                  nvarchar(255)  NULL,
    C4                  nvarchar(255)  NULL,
    C5                  nvarchar(255)  NULL,
    C6                  nvarchar(255)  NULL,
    C7                  nvarchar(255)  NULL,
    LeaveTypeId         int            NULL,
    LossOfHours         int            NULL
);
GO
