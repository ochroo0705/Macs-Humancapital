-- Онлайн цаг захиалга (Online Auto Service): MACS Firebird мэдээллийн санд нэмэх хүснэгтүүд.
-- Hand-written Firebird 3 DDL, SQL dialect 1 (no TIME, no BIGINT; DATE is a timestamp). Not a Django migration:
-- app/autoservice talks to MACS with raw SQL and Django never creates or alters MACS tables (registry.py).
--
-- WHY NEW TABLES AND NOT APPOINTMENTS
--   MACS's APPOINTMENTS/APPOINT_DETAIL belong to the restaurant/salon scheduler: they point at CLIENTS and
--   TABLE_RES (CHK2 requires one of them), PHONE is CHAR(10), APPOINT_DETAIL.ITEM_IDENT is a stock item and
--   EMP_IDENT is required. A car booking needs a branch, a car (CARS / CAR_REF / plate), MACS works (WORKS),
--   a status lifecycle and an optional fee, so the online booking gets its own OB_* tables and leaves
--   APPOINTMENTS to the desktop program.
--
-- DESIGN (see docs/online-booking.md, which also summarises how carservice.mn does it)
--   OB_SETTINGS       one row per BRANCH: online booking on/off, slot length, capacity, lead time, fee.
--   OB_HOURS          weekly working hours per branch (several rows per day = lunch break).
--   OB_DAY_OFF        dated exceptions: closed all day, special hours or another capacity.
--   OB_SERVICES       which MACS WORKS a branch offers online, with display name, duration and "from" price.
--   OB_BOOKINGS       the booking: branch, time, customer, car, status, fee, assignment, link to SERVCARDS.
--   OB_BOOKING_WORKS  the works chosen for a booking.
--   OB_STATUS_LOG     status history, written by a trigger.
--   OB_OTP            SMS one-time codes for confirming the phone number (hash only, never the code).
--   OB_BAYS           the branch's work bays (ажлын талбар); in macs_online_booking_bays_fb.sql, run after this.
--
-- CONVENTIONS (the MACS ones)
--   Integer ids from generators GEN_<TABLE>_ID, filled by a BEFORE INSERT trigger when the id is NULL
--   (the API takes them with SELECT GEN_ID(...) FROM RDB$DATABASE, as dir_edit.py does).
--   Foreign keys are <ENTITY>_IDENT. Audit columns REG_DATE / REG_USER. Times are local wall-clock (R12).
--   Times of day are minutes from midnight (SMALLINT 0..1440), because dialect 1 has no TIME type.
--   WDAY is ISO: 1 = Monday ... 7 = Sunday (Firebird's EXTRACT(WEEKDAY) gives 0 = Sunday; convert).
--   Statuses are short lower-case codes with a CHECK, like APPOINTMENTS.EVENT_STATUS.
--
-- CAPACITY AND DOUBLE BOOKING
--   The API counts the bookings that overlap a slot. To keep two customers from taking the last place at
--   the same moment it first runs  SELECT ... FROM OB_SETTINGS WHERE BRANCH_IDENT = ? WITH LOCK  in the
--   same transaction, which serialises the writers of one branch. No counter table is needed.
--
-- WHO RUNS THIS, AND WHEN
--   The database administrator, once, as SYSDBA, with isql:
--     isql -user SYSDBA -password *** <database.fdb> -i db/schema/macs_online_booking_fb.sql
--   Try it on a copy first (db/work/CARSERVICE_COPY.FDB). Undo: db/schema/macs_online_booking_fb_drop.sql.
--   The grants at the end are for the runtime login MACS_HR_RT (see scripts/grant_macs_fb.sql).

SET SQL DIALECT 1;
SET AUTODDL ON;

-- ---------------------------------------------------------------------------------------------------------
-- 1. Generators
CREATE GENERATOR GEN_OB_HOURS_ID;
CREATE GENERATOR GEN_OB_DAY_OFF_ID;
CREATE GENERATOR GEN_OB_SERVICES_ID;
CREATE GENERATOR GEN_OB_BOOKINGS_ID;
CREATE GENERATOR GEN_OB_BOOKING_WORKS_ID;
CREATE GENERATOR GEN_OB_STATUS_LOG_ID;
CREATE GENERATOR GEN_OB_OTP_ID;

-- ---------------------------------------------------------------------------------------------------------
-- 2. Branch settings (салбарын онлайн захиалгын тохиргоо)
CREATE TABLE OB_SETTINGS (
    BRANCH_IDENT    INTEGER NOT NULL,
    BOOKABLE        BOOLEAN DEFAULT FALSE NOT NULL,       -- online booking on; off = "утсаар холбогдоно уу"
    AUTO_CONFIRM    BOOLEAN DEFAULT FALSE NOT NULL,       -- new bookings start as confirmed, not pending
    SLOT_MINUTES    SMALLINT DEFAULT 30 NOT NULL,         -- grid step of the time picker
    SLOT_CAPACITY   SMALLINT DEFAULT 1 NOT NULL,          -- bookings that may start in one slot (lifts/bays)
    LEAD_MINUTES    SMALLINT DEFAULT 60 NOT NULL,         -- earliest booking = now + lead
    HORIZON_DAYS    SMALLINT DEFAULT 30 NOT NULL,         -- latest booking = today + horizon
    CANCEL_MINUTES  SMALLINT DEFAULT 60 NOT NULL,         -- the customer may cancel until start - this
    FEE_AMOUNT      NUMERIC(15, 2) DEFAULT 0 NOT NULL,    -- booking fee paid by QR right after booking; 0 = none
    PUBLIC_NAME     VARCHAR(80),                          -- name shown to customers (BRANCH.DESCRIPTION is 25)
    PUBLIC_PHONE    VARCHAR(30),
    ADDRESS         VARCHAR(200),
    LATITUDE        NUMERIC(9, 6),
    LONGITUDE       NUMERIC(9, 6),
    NOTE            VARCHAR(500),                         -- shown on the booking page
    REG_DATE        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    REG_USER        VARCHAR(20) DEFAULT USER,
    MODIFIED_DATE   TIMESTAMP,
    MODIFIED_USER   VARCHAR(20),
    CONSTRAINT PK_OB_SETTINGS PRIMARY KEY (BRANCH_IDENT),
    CONSTRAINT FK_OB_SETTINGS_BRANCH FOREIGN KEY (BRANCH_IDENT) REFERENCES BRANCH (BRANCH_ID) ON DELETE CASCADE,
    CONSTRAINT CHK_OB_SETTINGS_SLOT CHECK (SLOT_MINUTES BETWEEN 5 AND 480),
    CONSTRAINT CHK_OB_SETTINGS_CAP CHECK (SLOT_CAPACITY BETWEEN 1 AND 100),
    CONSTRAINT CHK_OB_SETTINGS_NUM CHECK (LEAD_MINUTES >= 0 AND HORIZON_DAYS BETWEEN 1 AND 366
                                          AND CANCEL_MINUTES >= 0 AND FEE_AMOUNT >= 0)
);

-- ---------------------------------------------------------------------------------------------------------
-- 3. Weekly working hours (долоо хоногийн ажлын цаг)
CREATE TABLE OB_HOURS (
    OBH_ID          INTEGER NOT NULL,
    BRANCH_IDENT    INTEGER NOT NULL,
    WDAY            SMALLINT NOT NULL,                    -- 1 = Monday ... 7 = Sunday
    OPEN_MIN        SMALLINT NOT NULL,                    -- 540 = 09:00
    CLOSE_MIN       SMALLINT NOT NULL,                    -- 1080 = 18:00
    CONSTRAINT PK_OB_HOURS PRIMARY KEY (OBH_ID),
    CONSTRAINT FK_OB_HOURS_BRANCH FOREIGN KEY (BRANCH_IDENT) REFERENCES OB_SETTINGS (BRANCH_IDENT) ON DELETE CASCADE,
    CONSTRAINT UQ_OB_HOURS UNIQUE (BRANCH_IDENT, WDAY, OPEN_MIN),
    CONSTRAINT CHK_OB_HOURS CHECK (WDAY BETWEEN 1 AND 7 AND OPEN_MIN >= 0 AND CLOSE_MIN <= 1440
                                   AND CLOSE_MIN > OPEN_MIN)
);

-- ---------------------------------------------------------------------------------------------------------
-- 4. Dated exceptions (амралтын өдөр, онцгой цаг)
CREATE TABLE OB_DAY_OFF (
    OBD_ID          INTEGER NOT NULL,
    BRANCH_IDENT    INTEGER NOT NULL,
    OFF_DATE        TIMESTAMP NOT NULL,                   -- the day, at midnight (dialect 1 has no pure DATE)
    OPEN_MIN        SMALLINT,                             -- NULL with CLOSE_MIN NULL = closed all day
    CLOSE_MIN       SMALLINT,
    CAPACITY        SMALLINT,                             -- NULL = OB_SETTINGS.SLOT_CAPACITY
    NOTE            VARCHAR(200),                         -- e.g. "Цагаан сар"
    REG_DATE        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    REG_USER        VARCHAR(20) DEFAULT USER,
    CONSTRAINT PK_OB_DAY_OFF PRIMARY KEY (OBD_ID),
    CONSTRAINT FK_OB_DAY_OFF_BRANCH FOREIGN KEY (BRANCH_IDENT) REFERENCES OB_SETTINGS (BRANCH_IDENT) ON DELETE CASCADE,
    CONSTRAINT UQ_OB_DAY_OFF UNIQUE (BRANCH_IDENT, OFF_DATE),
    CONSTRAINT CHK_OB_DAY_OFF CHECK ((OPEN_MIN IS NULL AND CLOSE_MIN IS NULL)
                                     OR (OPEN_MIN >= 0 AND CLOSE_MIN <= 1440 AND CLOSE_MIN > OPEN_MIN)),
    CONSTRAINT CHK_OB_DAY_OFF_CAP CHECK (CAPACITY IS NULL OR CAPACITY BETWEEN 0 AND 100)
);

-- ---------------------------------------------------------------------------------------------------------
-- 5. Works offered online (онлайнаар захиалах ажлууд; MACS WORKS-ээс сонгоно)
CREATE TABLE OB_SERVICES (
    OBS_ID          INTEGER NOT NULL,
    BRANCH_IDENT    INTEGER NOT NULL,
    WORK_IDENT      INTEGER NOT NULL,
    DISPLAY_NAME    VARCHAR(100),                         -- NULL = WORKS.DESCRIPTION
    DURATION_MIN    SMALLINT DEFAULT 60 NOT NULL,         -- how long the bay is busy
    PRICE_FROM      NUMERIC(15, 2),                       -- "...₮-с эхэлнэ"; NULL = WORKS.PRICE / not shown
    SORT_NO         SMALLINT DEFAULT 0 NOT NULL,
    ISACTIVE        BOOLEAN DEFAULT TRUE NOT NULL,
    REG_DATE        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    REG_USER        VARCHAR(20) DEFAULT USER,
    CONSTRAINT PK_OB_SERVICES PRIMARY KEY (OBS_ID),
    CONSTRAINT FK_OB_SERVICES_BRANCH FOREIGN KEY (BRANCH_IDENT) REFERENCES OB_SETTINGS (BRANCH_IDENT) ON DELETE CASCADE,
    CONSTRAINT FK_OB_SERVICES_WORK FOREIGN KEY (WORK_IDENT) REFERENCES WORKS (WORK_ID),
    CONSTRAINT UQ_OB_SERVICES UNIQUE (BRANCH_IDENT, WORK_IDENT),
    CONSTRAINT CHK_OB_SERVICES CHECK (DURATION_MIN BETWEEN 5 AND 1440 AND (PRICE_FROM IS NULL OR PRICE_FROM >= 0))
);

-- ---------------------------------------------------------------------------------------------------------
-- 6. Bookings (цаг захиалга)
CREATE TABLE OB_BOOKINGS (
    BOOKING_ID      INTEGER NOT NULL,
    DOC_NO          VARCHAR(16),                          -- shown to the customer, e.g. OB2612-000123
    BRANCH_IDENT    INTEGER NOT NULL,
    START_TIME      TIMESTAMP NOT NULL,
    END_TIME        TIMESTAMP NOT NULL,                   -- START_TIME + sum of OB_SERVICES.DURATION_MIN
    STATUS          VARCHAR(10) DEFAULT 'pending' NOT NULL,
    SOURCE          VARCHAR(8) DEFAULT 'web' NOT NULL,    -- web | app | phone | desk
    -- customer
    CUST_IDENT      INTEGER,                              -- MACS CUSTOMER when known / matched by phone
    CUST_NAME       VARCHAR(80),
    PHONE           VARCHAR(30) NOT NULL,
    PHONE_VERIFIED  BOOLEAN DEFAULT FALSE NOT NULL,       -- confirmed with OB_OTP
    EMAIL           VARCHAR(100),
    -- car
    CARS_IDENT      INTEGER,                              -- MACS CARS row when the plate is already known
    CAR_NO          VARCHAR(8),                           -- улсын дугаар (CARS.CAR_NO is 8)
    CAR_IDENT       INTEGER,                              -- CAR_REF make/model when chosen
    CAR_TEXT        VARCHAR(80),                          -- free text: "Toyota Prius 30"
    MAKE_YEAR       SMALLINT,
    MILEAGE         INTEGER,
    NOTE            VARCHAR(800),                         -- customer's description of the problem
    -- garage side
    EMP_IDENT       INTEGER,                              -- assigned master
    LIFT_NO         SMALLINT,                             -- assigned lift/bay, as SERVCARDS.LIFT_NO
    SERVCARD_IDENT  INTEGER,                              -- work order opened when the car arrives
    STAFF_NOTE      VARCHAR(500),
    -- fee (QPay)
    FEE_AMOUNT      NUMERIC(15, 2) DEFAULT 0 NOT NULL,
    FEE_STATUS      VARCHAR(8) DEFAULT 'none' NOT NULL,   -- none | unpaid | partial | paid | refunded
    PAID_AMOUNT     NUMERIC(15, 2) DEFAULT 0 NOT NULL,
    PAY_REF         VARCHAR(64),                          -- payment provider invoice id
    PAID_DATE       TIMESTAMP,
    -- lifecycle
    CONFIRMED_DATE  TIMESTAMP,
    CONFIRMED_USER  VARCHAR(20),
    CANCELLED_DATE  TIMESTAMP,
    CANCELLED_BY    VARCHAR(20),                          -- 'customer' or the staff user name
    CANCEL_REASON   VARCHAR(200),
    REMINDER_SENT   TIMESTAMP,                            -- SMS reminder sent at
    REG_DATE        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    REG_USER        VARCHAR(20) DEFAULT USER,
    MODIFIED_DATE   TIMESTAMP,
    MODIFIED_USER   VARCHAR(20),
    CONSTRAINT PK_OB_BOOKINGS PRIMARY KEY (BOOKING_ID),
    CONSTRAINT UQ_OB_BOOKINGS_DOC UNIQUE (DOC_NO),
    CONSTRAINT FK_OB_BOOKINGS_BRANCH FOREIGN KEY (BRANCH_IDENT) REFERENCES BRANCH (BRANCH_ID),
    CONSTRAINT FK_OB_BOOKINGS_CUST FOREIGN KEY (CUST_IDENT) REFERENCES CUSTOMER (CUST_ID) ON DELETE SET NULL,
    CONSTRAINT FK_OB_BOOKINGS_CARS FOREIGN KEY (CARS_IDENT) REFERENCES CARS (CARS_ID) ON DELETE SET NULL,
    CONSTRAINT FK_OB_BOOKINGS_CAR FOREIGN KEY (CAR_IDENT) REFERENCES CAR_REF (CAR_ID) ON DELETE SET NULL,
    CONSTRAINT FK_OB_BOOKINGS_EMP FOREIGN KEY (EMP_IDENT) REFERENCES EMPLOYEE (EMPLOYEE_ID) ON DELETE SET NULL,
    CONSTRAINT FK_OB_BOOKINGS_SERVCARD FOREIGN KEY (SERVCARD_IDENT) REFERENCES SERVCARDS (SERVCARD_ID) ON DELETE SET NULL,
    CONSTRAINT CHK_OB_BOOKINGS_TIME CHECK (END_TIME > START_TIME),
    CONSTRAINT CHK_OB_BOOKINGS_STATUS CHECK (STATUS IN ('pending', 'confirmed', 'arrived', 'done', 'cancelled', 'noshow')),
    CONSTRAINT CHK_OB_BOOKINGS_SOURCE CHECK (SOURCE IN ('web', 'app', 'phone', 'desk')),
    CONSTRAINT CHK_OB_BOOKINGS_FEE CHECK (FEE_STATUS IN ('none', 'unpaid', 'partial', 'paid', 'refunded')
                                          AND FEE_AMOUNT >= 0 AND PAID_AMOUNT >= 0),
    CONSTRAINT CHK_OB_BOOKINGS_CAR CHECK (CARS_IDENT IS NOT NULL OR CAR_NO IS NOT NULL OR CAR_TEXT IS NOT NULL)
);
CREATE INDEX IX_OB_BOOKINGS_SLOT ON OB_BOOKINGS (BRANCH_IDENT, START_TIME);
CREATE INDEX IX_OB_BOOKINGS_PHONE ON OB_BOOKINGS (PHONE);
CREATE INDEX IX_OB_BOOKINGS_CARNO ON OB_BOOKINGS (CAR_NO);
CREATE INDEX IX_OB_BOOKINGS_STATUS ON OB_BOOKINGS (STATUS);

-- ---------------------------------------------------------------------------------------------------------
-- 7. Works of a booking (захиалгын ажлууд)
CREATE TABLE OB_BOOKING_WORKS (
    OBW_ID          INTEGER NOT NULL,
    BOOKING_IDENT   INTEGER NOT NULL,
    WORK_IDENT      INTEGER NOT NULL,
    QUANTITY        NUMERIC(15, 2) DEFAULT 1 NOT NULL,
    PRICE           NUMERIC(15, 2),                       -- estimate shown at booking time
    DURATION_MIN    SMALLINT,                             -- copied from OB_SERVICES at booking time
    CONSTRAINT PK_OB_BOOKING_WORKS PRIMARY KEY (OBW_ID),
    CONSTRAINT FK_OB_BOOKING_WORKS_BOOKING FOREIGN KEY (BOOKING_IDENT) REFERENCES OB_BOOKINGS (BOOKING_ID) ON DELETE CASCADE,
    CONSTRAINT FK_OB_BOOKING_WORKS_WORK FOREIGN KEY (WORK_IDENT) REFERENCES WORKS (WORK_ID),
    CONSTRAINT UQ_OB_BOOKING_WORKS UNIQUE (BOOKING_IDENT, WORK_IDENT),
    CONSTRAINT CHK_OB_BOOKING_WORKS CHECK (QUANTITY > 0 AND (PRICE IS NULL OR PRICE >= 0))
);

-- ---------------------------------------------------------------------------------------------------------
-- 8. Status history (төлөвийн түүх), filled by OB_BOOKINGS_AI / OB_BOOKINGS_AU
CREATE TABLE OB_STATUS_LOG (
    OBL_ID          INTEGER NOT NULL,
    BOOKING_IDENT   INTEGER NOT NULL,
    OLD_STATUS      VARCHAR(10),
    NEW_STATUS      VARCHAR(10) NOT NULL,
    CHANGED_DATE    TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CHANGED_BY      VARCHAR(20),
    CONSTRAINT PK_OB_STATUS_LOG PRIMARY KEY (OBL_ID),
    CONSTRAINT FK_OB_STATUS_LOG_BOOKING FOREIGN KEY (BOOKING_IDENT) REFERENCES OB_BOOKINGS (BOOKING_ID) ON DELETE CASCADE
);

-- ---------------------------------------------------------------------------------------------------------
-- 9. SMS one-time codes (утасны баталгаажуулалт)
CREATE TABLE OB_OTP (
    OTP_ID          INTEGER NOT NULL,
    PHONE           VARCHAR(30) NOT NULL,
    CODE_HASH       VARCHAR(128) NOT NULL,                -- salted hash of the 6-digit code, never the code
    PURPOSE         VARCHAR(10) DEFAULT 'booking' NOT NULL,
    EXPIRES_AT      TIMESTAMP NOT NULL,
    ATTEMPTS        SMALLINT DEFAULT 0 NOT NULL,          -- wrong tries; the API refuses after a limit
    USED_AT         TIMESTAMP,
    CLIENT_IP       VARCHAR(45),
    REG_DATE        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT PK_OB_OTP PRIMARY KEY (OTP_ID)
);
CREATE INDEX IX_OB_OTP_PHONE ON OB_OTP (PHONE, REG_DATE);

-- ---------------------------------------------------------------------------------------------------------
-- 10. Triggers: ids from generators, MODIFIED_*, status history
SET TERM ^ ;

CREATE TRIGGER OB_HOURS_BI FOR OB_HOURS ACTIVE BEFORE INSERT POSITION 0 AS
BEGIN
  IF (NEW.OBH_ID IS NULL) THEN NEW.OBH_ID = GEN_ID(GEN_OB_HOURS_ID, 1);
END^

CREATE TRIGGER OB_DAY_OFF_BI FOR OB_DAY_OFF ACTIVE BEFORE INSERT POSITION 0 AS
BEGIN
  IF (NEW.OBD_ID IS NULL) THEN NEW.OBD_ID = GEN_ID(GEN_OB_DAY_OFF_ID, 1);
END^

CREATE TRIGGER OB_SERVICES_BI FOR OB_SERVICES ACTIVE BEFORE INSERT POSITION 0 AS
BEGIN
  IF (NEW.OBS_ID IS NULL) THEN NEW.OBS_ID = GEN_ID(GEN_OB_SERVICES_ID, 1);
END^

CREATE TRIGGER OB_SETTINGS_BU FOR OB_SETTINGS ACTIVE BEFORE UPDATE POSITION 0 AS
BEGIN
  NEW.MODIFIED_DATE = CURRENT_TIMESTAMP;
  IF (NEW.MODIFIED_USER IS NULL OR NEW.MODIFIED_USER = OLD.MODIFIED_USER) THEN NEW.MODIFIED_USER = USER;
END^

CREATE TRIGGER OB_BOOKINGS_BI FOR OB_BOOKINGS ACTIVE BEFORE INSERT POSITION 0 AS
BEGIN
  IF (NEW.BOOKING_ID IS NULL) THEN NEW.BOOKING_ID = GEN_ID(GEN_OB_BOOKINGS_ID, 1);
  IF (NEW.DOC_NO IS NULL) THEN
    NEW.DOC_NO = 'OB' || LPAD(MOD(EXTRACT(YEAR FROM CURRENT_TIMESTAMP), 100), 2, '0')
                      || LPAD(EXTRACT(MONTH FROM CURRENT_TIMESTAMP), 2, '0') || '-'
                      || LPAD(NEW.BOOKING_ID, 6, '0');
  IF (NEW.STATUS = 'confirmed' AND NEW.CONFIRMED_DATE IS NULL) THEN NEW.CONFIRMED_DATE = CURRENT_TIMESTAMP;
END^

CREATE TRIGGER OB_BOOKINGS_BU FOR OB_BOOKINGS ACTIVE BEFORE UPDATE POSITION 0 AS
BEGIN
  NEW.MODIFIED_DATE = CURRENT_TIMESTAMP;
  -- The API sets MODIFIED_USER to the staff user or 'customer'; an update that does not set it is the login's.
  IF (NEW.MODIFIED_USER IS NULL OR NEW.MODIFIED_USER = OLD.MODIFIED_USER) THEN NEW.MODIFIED_USER = USER;
  IF (NEW.STATUS IS DISTINCT FROM OLD.STATUS) THEN
  BEGIN
    IF (NEW.STATUS = 'confirmed' AND NEW.CONFIRMED_DATE IS NULL) THEN NEW.CONFIRMED_DATE = CURRENT_TIMESTAMP;
    IF (NEW.STATUS = 'cancelled' AND NEW.CANCELLED_DATE IS NULL) THEN NEW.CANCELLED_DATE = CURRENT_TIMESTAMP;
  END
END^

CREATE TRIGGER OB_BOOKINGS_AI FOR OB_BOOKINGS ACTIVE AFTER INSERT POSITION 0 AS
BEGIN
  INSERT INTO OB_STATUS_LOG (OBL_ID, BOOKING_IDENT, OLD_STATUS, NEW_STATUS, CHANGED_BY)
  VALUES (GEN_ID(GEN_OB_STATUS_LOG_ID, 1), NEW.BOOKING_ID, NULL, NEW.STATUS, COALESCE(NEW.REG_USER, USER));
END^

CREATE TRIGGER OB_BOOKINGS_AU FOR OB_BOOKINGS ACTIVE AFTER UPDATE POSITION 0 AS
BEGIN
  IF (NEW.STATUS IS DISTINCT FROM OLD.STATUS) THEN
    INSERT INTO OB_STATUS_LOG (OBL_ID, BOOKING_IDENT, OLD_STATUS, NEW_STATUS, CHANGED_BY)
    VALUES (GEN_ID(GEN_OB_STATUS_LOG_ID, 1), NEW.BOOKING_ID, OLD.STATUS, NEW.STATUS,
            COALESCE(NEW.MODIFIED_USER, USER));
END^

CREATE TRIGGER OB_BOOKING_WORKS_BI FOR OB_BOOKING_WORKS ACTIVE BEFORE INSERT POSITION 0 AS
BEGIN
  IF (NEW.OBW_ID IS NULL) THEN NEW.OBW_ID = GEN_ID(GEN_OB_BOOKING_WORKS_ID, 1);
END^

CREATE TRIGGER OB_OTP_BI FOR OB_OTP ACTIVE BEFORE INSERT POSITION 0 AS
BEGIN
  IF (NEW.OTP_ID IS NULL) THEN NEW.OTP_ID = GEN_ID(GEN_OB_OTP_ID, 1);
END^

SET TERM ; ^

COMMIT;

-- ---------------------------------------------------------------------------------------------------------
-- 11. Grants for the runtime login (the Django app). Nothing here is a password.
GRANT SELECT, INSERT, UPDATE, DELETE ON OB_SETTINGS TO MACS_HR_RT;
GRANT SELECT, INSERT, UPDATE, DELETE ON OB_HOURS TO MACS_HR_RT;
GRANT SELECT, INSERT, UPDATE, DELETE ON OB_DAY_OFF TO MACS_HR_RT;
GRANT SELECT, INSERT, UPDATE, DELETE ON OB_SERVICES TO MACS_HR_RT;
GRANT SELECT, INSERT, UPDATE, DELETE ON OB_BOOKINGS TO MACS_HR_RT;
GRANT SELECT, INSERT, UPDATE, DELETE ON OB_BOOKING_WORKS TO MACS_HR_RT;
GRANT SELECT, INSERT ON OB_STATUS_LOG TO MACS_HR_RT;
GRANT SELECT, INSERT, UPDATE, DELETE ON OB_OTP TO MACS_HR_RT;
GRANT USAGE ON SEQUENCE GEN_OB_HOURS_ID TO MACS_HR_RT;
GRANT USAGE ON SEQUENCE GEN_OB_DAY_OFF_ID TO MACS_HR_RT;
GRANT USAGE ON SEQUENCE GEN_OB_SERVICES_ID TO MACS_HR_RT;
GRANT USAGE ON SEQUENCE GEN_OB_BOOKINGS_ID TO MACS_HR_RT;
GRANT USAGE ON SEQUENCE GEN_OB_BOOKING_WORKS_ID TO MACS_HR_RT;
GRANT USAGE ON SEQUENCE GEN_OB_STATUS_LOG_ID TO MACS_HR_RT;
GRANT USAGE ON SEQUENCE GEN_OB_OTP_ID TO MACS_HR_RT;
COMMIT;
