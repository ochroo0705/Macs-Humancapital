-- Онлайн цаг захиалга: ажлын талбар (work bays / lifts) of a branch. Run after macs_online_booking_fb.sql, on a new
-- database and on one that already has the OB_* tables. Firebird 3, SQL dialect 1, as SYSDBA with isql:
--   isql -user SYSDBA -password *** <database.fdb> -i db/schema/macs_online_booking_bays_fb.sql
-- Undo: the OB_BAYS lines at the top of macs_online_booking_fb_drop.sql.
--
-- A branch lists its bays (1-р лифт, Дугуйн талбар...). While it has active bays, their number is the branch's
-- capacity: the API writes it into OB_SETTINGS.SLOT_CAPACITY when the bays are saved, so the slot count keeps
-- reading that one column. A branch without bays keeps the number typed into SLOT_CAPACITY.
-- OB_BOOKINGS.LIFT_NO holds the BAY_NO the booking is assigned to; the API refuses a bay that another active
-- booking holds at an overlapping time.

SET SQL DIALECT 1;
SET AUTODDL ON;

CREATE GENERATOR GEN_OB_BAYS_ID;

CREATE TABLE OB_BAYS (
    OBB_ID          INTEGER NOT NULL,
    BRANCH_IDENT    INTEGER NOT NULL,
    BAY_NO          SMALLINT NOT NULL,                    -- the number OB_BOOKINGS.LIFT_NO points at
    NAME            VARCHAR(60) NOT NULL,                 -- e.g. "1-р лифт", "Дугуйн талбар"
    NOTE            VARCHAR(200),                         -- what the bay is for
    ISACTIVE        BOOLEAN DEFAULT TRUE NOT NULL,        -- inactive: kept for old bookings, not counted
    REG_DATE        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    REG_USER        VARCHAR(20) DEFAULT USER,
    CONSTRAINT PK_OB_BAYS PRIMARY KEY (OBB_ID),
    CONSTRAINT FK_OB_BAYS_BRANCH FOREIGN KEY (BRANCH_IDENT) REFERENCES OB_SETTINGS (BRANCH_IDENT) ON DELETE CASCADE,
    CONSTRAINT UQ_OB_BAYS UNIQUE (BRANCH_IDENT, BAY_NO),
    CONSTRAINT CHK_OB_BAYS CHECK (BAY_NO BETWEEN 1 AND 999)
);

SET TERM ^ ;
CREATE TRIGGER OB_BAYS_BI FOR OB_BAYS ACTIVE BEFORE INSERT POSITION 0 AS
BEGIN
  IF (NEW.OBB_ID IS NULL) THEN NEW.OBB_ID = GEN_ID(GEN_OB_BAYS_ID, 1);
END^
SET TERM ; ^

COMMIT;

GRANT SELECT, INSERT, UPDATE, DELETE ON OB_BAYS TO MACS_HR_RT;
GRANT USAGE ON SEQUENCE GEN_OB_BAYS_ID TO MACS_HR_RT;
COMMIT;
