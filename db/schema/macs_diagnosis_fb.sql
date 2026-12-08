-- Оношилгооны загвар ба тайлан (Online Auto Service): MACS Firebird мэдээллийн санд нэмэх хүснэгтүүд.
-- Hand-written Firebird 3 DDL, SQL dialect 1. Not a Django migration: app/autoservice talks to MACS with raw SQL
-- (registry.py). Same conventions as db/schema/macs_online_booking_fb.sql.
--
-- DESIGN (borrowed from carservice.mn's diagnostics, see docs/online-booking.md for the platform)
--   DG_TEMPLATES  a checklist template: sections -> items, kept as JSON in SCHEMA_JSON. VERSION goes up when the
--                 schema of a template that already has reports changes. IS_SYSTEM templates are read-only
--                 (copy them to change); a template with reports is archived (ISACTIVE = FALSE), never deleted.
--   DG_REPORTS    one filled sheet: a copy of the template schema it was filled with (TEMPLATE_JSON) and the
--                 answers (ANSWERS_JSON), the car, mileage, mechanic, overall SEVERITY, summary and advice.
--                 STATUS draft -> done; only drafts may be changed or deleted.
--
-- TEMPLATE JSON   {"sections":[{"id":"s1","title":"...","items":[{"id":"s1i1","label":"...","type":"check",
--                  "required":true}, {"type":"select","options":[{"id":"a","label":"...","level":"warn"}]},
--                  {"type":"number","unit":"мм"}, {"type":"text"}, {"type":"yesno"}]}]}
--                 check = Хэвийн / Анхаарах / Солих (ok / warn / bad); level of a select option is optional.
-- ANSWERS JSON    {"<item id>": {"value": ..., "note": "..."}}
-- SEVERITY        good | warn | bad: computed from the answers (any bad -> bad, any warn -> warn), staff may
--                 change it.
--
-- WHO RUNS THIS, AND WHEN
--   The database administrator, once, as SYSDBA, with isql, after macs_online_booking_fb.sql (DG_REPORTS points
--   at OB_BOOKINGS):  isql -user SYSDBA -password *** <database.fdb> -i db/schema/macs_diagnosis_fb.sql
--   Undo: db/schema/macs_diagnosis_fb_drop.sql. The seed at the end (section 5) adds the three system templates;
--   it is generated from app/autoservice/diagnosis_seed.py (python app/autoservice/diagnosis_seed.py --sql).

SET SQL DIALECT 1;
SET AUTODDL ON;

-- ---------------------------------------------------------------------------------------------------------
-- 1. Generators
CREATE GENERATOR GEN_DG_TEMPLATES_ID;
CREATE GENERATOR GEN_DG_REPORTS_ID;

-- ---------------------------------------------------------------------------------------------------------
-- 2. Templates (оношилгооны загвар)
CREATE TABLE DG_TEMPLATES (
    TEMPLATE_ID     INTEGER NOT NULL,
    NAME            VARCHAR(100) NOT NULL,
    DESCRIPTION     VARCHAR(500),
    KIND            VARCHAR(16) DEFAULT 'general' NOT NULL,
    SCHEMA_JSON     BLOB SUB_TYPE TEXT CHARACTER SET UTF8 NOT NULL,
    VERSION         INTEGER DEFAULT 1 NOT NULL,
    IS_SYSTEM       BOOLEAN DEFAULT FALSE NOT NULL,
    ISACTIVE        BOOLEAN DEFAULT TRUE NOT NULL,
    WORK_IDENT      INTEGER,                              -- the MACS work this check is billed as (optional)
    PRICE           NUMERIC(15, 2),
    DURATION_MIN    SMALLINT,
    SORT_NO         SMALLINT DEFAULT 0 NOT NULL,
    REG_DATE        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    REG_USER        VARCHAR(20) DEFAULT USER,
    MODIFIED_DATE   TIMESTAMP,
    MODIFIED_USER   VARCHAR(20),
    CONSTRAINT PK_DG_TEMPLATES PRIMARY KEY (TEMPLATE_ID),
    CONSTRAINT FK_DG_TEMPLATES_WORK FOREIGN KEY (WORK_IDENT) REFERENCES WORKS (WORK_ID) ON DELETE SET NULL,
    CONSTRAINT CHK_DG_TEMPLATES_KIND CHECK (KIND IN ('general', 'post_service', 'pre_purchase', 'maintenance', 'intake')),
    CONSTRAINT CHK_DG_TEMPLATES_NUM CHECK (VERSION >= 1 AND (PRICE IS NULL OR PRICE >= 0)
                                           AND (DURATION_MIN IS NULL OR DURATION_MIN BETWEEN 1 AND 1440))
);

-- ---------------------------------------------------------------------------------------------------------
-- 3. Reports (оношилгооны тайлан)
CREATE TABLE DG_REPORTS (
    REPORT_ID        INTEGER NOT NULL,
    DOC_NO           VARCHAR(16),                         -- DG2612-000001, set by DG_REPORTS_BI
    TEMPLATE_IDENT   INTEGER NOT NULL,
    TEMPLATE_VERSION INTEGER NOT NULL,
    TEMPLATE_NAME    VARCHAR(100) NOT NULL,
    TEMPLATE_JSON    BLOB SUB_TYPE TEXT CHARACTER SET UTF8 NOT NULL,   -- the schema as it was filled
    ANSWERS_JSON     BLOB SUB_TYPE TEXT CHARACTER SET UTF8,
    BRANCH_IDENT     INTEGER,
    -- car and customer
    CARS_IDENT       INTEGER,
    CAR_NO           VARCHAR(8),
    CAR_TEXT         VARCHAR(80),
    MILEAGE          INTEGER,
    CUST_IDENT       INTEGER,
    CUST_NAME        VARCHAR(80),
    PHONE            VARCHAR(30),
    -- links
    SERVCARD_IDENT   INTEGER,
    BOOKING_IDENT    INTEGER,
    MECHANIC_IDENT   INTEGER,                             -- the mechanic (MACS keeps them in CUSTOMER, EMPLOYEE = 'yes')
    MECHANIC_NAME    VARCHAR(80),
    -- result
    STATUS           VARCHAR(8) DEFAULT 'draft' NOT NULL,
    SEVERITY         VARCHAR(4),
    SUMMARY          VARCHAR(800),
    RECOMMENDATION   VARCHAR(800),
    FINISHED_DATE    TIMESTAMP,
    FINISHED_USER    VARCHAR(20),
    REG_DATE         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    REG_USER         VARCHAR(20) DEFAULT USER,
    MODIFIED_DATE    TIMESTAMP,
    MODIFIED_USER    VARCHAR(20),
    CONSTRAINT PK_DG_REPORTS PRIMARY KEY (REPORT_ID),
    CONSTRAINT UQ_DG_REPORTS_DOC UNIQUE (DOC_NO),
    CONSTRAINT FK_DG_REPORTS_TEMPLATE FOREIGN KEY (TEMPLATE_IDENT) REFERENCES DG_TEMPLATES (TEMPLATE_ID),
    CONSTRAINT FK_DG_REPORTS_BRANCH FOREIGN KEY (BRANCH_IDENT) REFERENCES BRANCH (BRANCH_ID) ON DELETE SET NULL,
    CONSTRAINT FK_DG_REPORTS_CARS FOREIGN KEY (CARS_IDENT) REFERENCES CARS (CARS_ID) ON DELETE SET NULL,
    CONSTRAINT FK_DG_REPORTS_CUST FOREIGN KEY (CUST_IDENT) REFERENCES CUSTOMER (CUST_ID) ON DELETE SET NULL,
    CONSTRAINT FK_DG_REPORTS_SERVCARD FOREIGN KEY (SERVCARD_IDENT) REFERENCES SERVCARDS (SERVCARD_ID) ON DELETE SET NULL,
    CONSTRAINT FK_DG_REPORTS_BOOKING FOREIGN KEY (BOOKING_IDENT) REFERENCES OB_BOOKINGS (BOOKING_ID) ON DELETE SET NULL,
    CONSTRAINT FK_DG_REPORTS_MECHANIC FOREIGN KEY (MECHANIC_IDENT) REFERENCES CUSTOMER (CUST_ID) ON DELETE SET NULL,
    CONSTRAINT CHK_DG_REPORTS_STATUS CHECK (STATUS IN ('draft', 'done')),
    CONSTRAINT CHK_DG_REPORTS_SEVERITY CHECK (SEVERITY IS NULL OR SEVERITY IN ('good', 'warn', 'bad')),
    CONSTRAINT CHK_DG_REPORTS_MILEAGE CHECK (MILEAGE IS NULL OR MILEAGE >= 0)
);
CREATE INDEX IX_DG_REPORTS_DATE ON DG_REPORTS (REG_DATE);
CREATE INDEX IX_DG_REPORTS_CARNO ON DG_REPORTS (CAR_NO);
CREATE INDEX IX_DG_REPORTS_TEMPLATE ON DG_REPORTS (TEMPLATE_IDENT);

-- ---------------------------------------------------------------------------------------------------------
-- 4. Triggers
SET TERM ^ ;

CREATE TRIGGER DG_TEMPLATES_BI FOR DG_TEMPLATES ACTIVE BEFORE INSERT POSITION 0 AS
BEGIN
  IF (NEW.TEMPLATE_ID IS NULL) THEN NEW.TEMPLATE_ID = GEN_ID(GEN_DG_TEMPLATES_ID, 1);
END^

CREATE TRIGGER DG_TEMPLATES_BU FOR DG_TEMPLATES ACTIVE BEFORE UPDATE POSITION 0 AS
BEGIN
  NEW.MODIFIED_DATE = CURRENT_TIMESTAMP;
  IF (NEW.MODIFIED_USER IS NULL OR NEW.MODIFIED_USER = OLD.MODIFIED_USER) THEN NEW.MODIFIED_USER = USER;
END^

CREATE TRIGGER DG_REPORTS_BI FOR DG_REPORTS ACTIVE BEFORE INSERT POSITION 0 AS
BEGIN
  IF (NEW.REPORT_ID IS NULL) THEN NEW.REPORT_ID = GEN_ID(GEN_DG_REPORTS_ID, 1);
  IF (NEW.DOC_NO IS NULL) THEN
    NEW.DOC_NO = 'DG' || LPAD(MOD(EXTRACT(YEAR FROM CURRENT_TIMESTAMP), 100), 2, '0')
                      || LPAD(EXTRACT(MONTH FROM CURRENT_TIMESTAMP), 2, '0') || '-'
                      || LPAD(NEW.REPORT_ID, 6, '0');
END^

CREATE TRIGGER DG_REPORTS_BU FOR DG_REPORTS ACTIVE BEFORE UPDATE POSITION 0 AS
BEGIN
  NEW.MODIFIED_DATE = CURRENT_TIMESTAMP;
  IF (NEW.MODIFIED_USER IS NULL OR NEW.MODIFIED_USER = OLD.MODIFIED_USER) THEN NEW.MODIFIED_USER = USER;
  IF (NEW.STATUS = 'done' AND OLD.STATUS = 'draft' AND NEW.FINISHED_DATE IS NULL) THEN
    NEW.FINISHED_DATE = CURRENT_TIMESTAMP;
END^

SET TERM ; ^

COMMIT;

-- ---------------------------------------------------------------------------------------------------------
-- 5. System templates (generated: python app/autoservice/diagnosis_seed.py --sql)
-- SEED BEGIN
INSERT INTO DG_TEMPLATES (NAME, KIND, DESCRIPTION, SCHEMA_JSON, IS_SYSTEM, SORT_NO, REG_USER) VALUES ('Автомашины ерөнхий оношилгоо', 'general', 'Хүлээн авалт, тос шингэн, хөдөлгүүр, тоормос, явах эд анги, цахилгаан, дугуй.',
  '{"sections":[{"id":"s1","title":"Хүлээн авалт","items":[{"id":"s1i1","label":"Хийгдэх ажлын захиалга","type":"text","required":true},{"id":"s1i2","label":"Гадна биеийн гэмтэл","type":"select","required":false,"options":[{"id":"o1","label":"Хэвийн","level":"ok"},{"id":"o2","label":"Гэмтэлтэй","level":"warn"}]},{"id":"s1i3","label":"Шатахууны үлдэгдэл","type":"number","required":false,"unit":"л"},{"id":"s1i4","label":"Үйлчлүүлэгчтэй ярилцсан байдал","type":"text","required":false}]},{"id":"s2","title":"Тос, шингэн","items":[{"id":"s2i1","label":"Хөдөлгүүрийн тос","type":"check","required":true},{"id":"s2i2","label":"Хурдны хайрцагны шингэн","type":"check","required":true},{"id":"s2i3","label":"Хурдны хайрцагны төрөл","type":"select","required":false,"options":[{"id":"o1","label":"DII"},{"id":"o2","label":"T4"},{"id":"o3","label":"WA"},{"id":"o4","label":"CVT"}]},{"id":"s2i4","label":"Хөргөлтийн шингэн","type":"check","required":false},{"id":"s2i5","label":"Хөргөлтийн шингэний хэмжээ","type":"number","required":false,"unit":"л"},{"id":"s2i6","label":"Тоормосны шингэн","type":"check","required":false},{"id":"s2i7","label":"Жолооны гидравлик шингэн","type":"check","required":false},{"id":"s2i8","label":"Тосны шүүлтүүрийн код/нэр","type":"text","required":false}]},{"id":"s3","title":"Хөдөлгүүр","items":[{"id":"s3i1","label":"Асалт","type":"check","required":false},{"id":"s3i2","label":"Сул эргэлт, чимээ","type":"check","required":false},{"id":"s3i3","label":"Тос, шингэн гоожилт","type":"check","required":false},{"id":"s3i4","label":"Агаар шүүгч","type":"check","required":false},{"id":"s3i5","label":"Оч асаах лаа","type":"check","required":false},{"id":"s3i6","label":"Хөдөлгүүрийн дэр","type":"check","required":false},{"id":"s3i7","label":"Оосор (ремень)","type":"check","required":false},{"id":"s3i8","label":"Алдааны код (OBD-II)","type":"text","required":false}]},{"id":"s4","title":"Тоормос","items":[{"id":"s4i1","label":"Колодка","type":"check","required":false,"positions":[{"id":"F","label":"Урд"},{"id":"R","label":"Хойд"}]},{"id":"s4i2","label":"Диск","type":"check","required":false,"positions":[{"id":"F","label":"Урд"},{"id":"R","label":"Хойд"}]},{"id":"s4i3","label":"Колодкын зузаан","type":"number","required":false,"unit":"мм","positions":[{"id":"FL","label":"Урд зүүн"},{"id":"FR","label":"Урд баруун"},{"id":"RL","label":"Хойд зүүн"},{"id":"RR","label":"Хойд баруун"}]},{"id":"s4i4","label":"Гар тоормос","type":"check","required":false}]},{"id":"s5","title":"Явах эд анги","items":[{"id":"s5i1","label":"Амортизатор","type":"check","required":false,"positions":[{"id":"FL","label":"Урд зүүн"},{"id":"FR","label":"Урд баруун"},{"id":"RL","label":"Хойд зүүн"},{"id":"RR","label":"Хойд баруун"}]},{"id":"s5i2","label":"Шаровой","type":"check","required":false,"positions":[{"id":"L","label":"Зүүн"},{"id":"R","label":"Баруун"}]},{"id":"s5i3","label":"Рулийн тяг, наконечник","type":"check","required":false,"positions":[{"id":"L","label":"Зүүн"},{"id":"R","label":"Баруун"}]},{"id":"s5i4","label":"Резин втулка","type":"check","required":false},{"id":"s5i5","label":"Пыльник","type":"check","required":false,"positions":[{"id":"L","label":"Зүүн"},{"id":"R","label":"Баруун"}]},{"id":"s5i6","label":"Дугуйн холхивч","type":"check","required":false,"positions":[{"id":"FL","label":"Урд зүүн"},{"id":"FR","label":"Урд баруун"},{"id":"RL","label":"Хойд зүүн"},{"id":"RR","label":"Хойд баруун"}]}]},{"id":"s6","title":"Цахилгаан","items":[{"id":"s6i1","label":"Аккумуляторын хүчдэл","type":"number","required":false,"unit":"В"},{"id":"s6i2","label":"Генераторын цэнэглэлт","type":"number","required":false,"unit":"В"},{"id":"s6i3","label":"Гэрэл, дохио","type":"check","required":false},{"id":"s6i4","label":"Агааржуулагч, халаагуур","type":"check","required":false},{"id":"s6i5","label":"Самбарын анхааруулах гэрэл","type":"check","required":false}]},{"id":"s7","title":"Дугуй","items":[{"id":"s7i1","label":"Хээний гүн","type":"number","required":false,"unit":"мм","positions":[{"id":"FL","label":"Урд зүүн"},{"id":"FR","label":"Урд баруун"},{"id":"RL","label":"Хойд зүүн"},{"id":"RR","label":"Хойд баруун"}]},{"id":"s7i2","label":"Дугуйн даралт","type":"check","required":false,"positions":[{"id":"FL","label":"Урд зүүн"},{"id":"FR","label":"Урд баруун"},{"id":"RL","label":"Хойд зүүн"},{"id":"RR","label":"Хойд баруун"}]},{"id":"s7i3","label":"Дугуйн гадна байдал","type":"check","required":false,"positions":[{"id":"FL","label":"Урд зүүн"},{"id":"FR","label":"Урд баруун"},{"id":"RL","label":"Хойд зүүн"},{"id":"RR","label":"Хойд баруун"}]},{"id":"s7i4","label":"Нөөц дугуй байгаа","type":"yesno","required":false}]}]}',
  TRUE, 0, 'system');
INSERT INTO DG_TEMPLATES (NAME, KIND, DESCRIPTION, SCHEMA_JSON, IS_SYSTEM, SORT_NO, REG_USER) VALUES ('Үйлчилгээний дараах шалгалт', 'post_service', 'Засвар, үйлчилгээ дууссаны дараа машин хүлээлгэн өгөхийн өмнөх шалгалт.',
  '{"sections":[{"id":"s1","title":"Хийгдсэн ажил","items":[{"id":"s1i1","label":"Хийгдсэн ажлын товч","type":"text","required":true},{"id":"s1i2","label":"Сольсон сэлбэг, материал","type":"text","required":false}]},{"id":"s2","title":"Шалгалт","items":[{"id":"s2i1","label":"Тос, шингэний түвшин","type":"check","required":true},{"id":"s2i2","label":"Гоожилт","type":"check","required":true},{"id":"s2i3","label":"Боолт, хавчаар чангалсан","type":"yesno","required":true},{"id":"s2i4","label":"Самбарт алдааны гэрэл асаагүй","type":"yesno","required":true},{"id":"s2i5","label":"Туршилтын жолоодлого","type":"check","required":false},{"id":"s2i6","label":"Машин цэвэр хүлээлгэн өгсөн","type":"yesno","required":false}]},{"id":"s3","title":"Дараагийн үйлчилгээ","items":[{"id":"s3i1","label":"Дараагийн тос солих гүйлт","type":"number","required":false,"unit":"км"},{"id":"s3i2","label":"Үйлчлүүлэгчид өгөх зөвлөмж","type":"text","required":false}]}]}',
  TRUE, 1, 'system');
INSERT INTO DG_TEMPLATES (NAME, KIND, DESCRIPTION, SCHEMA_JSON, IS_SYSTEM, SORT_NO, REG_USER) VALUES ('Худалдан авахын өмнөх үзлэг', 'pre_purchase', 'Машин худалдан авахын өмнө бичиг баримт, кузов, техникийн байдлыг шалгах.',
  '{"sections":[{"id":"s1","title":"Бичиг баримт","items":[{"id":"s1i1","label":"VIN, арлын дугаар тохирсон","type":"yesno","required":true},{"id":"s1i2","label":"Гүйлт","type":"number","required":true,"unit":"км"},{"id":"s1i3","label":"Үйлдвэрлэсэн он","type":"number","required":false}]},{"id":"s2","title":"Кузов","items":[{"id":"s2i1","label":"Будаг","type":"check","required":false},{"id":"s2i2","label":"Зэврэлт","type":"check","required":false},{"id":"s2i3","label":"Осолд орсон шинж","type":"select","required":false,"options":[{"id":"o1","label":"Үгүй","level":"ok"},{"id":"o2","label":"Сэжигтэй","level":"warn"},{"id":"o3","label":"Тийм","level":"bad"}]},{"id":"s2i4","label":"Шил, толь","type":"check","required":false}]},{"id":"s3","title":"Хөдөлгүүр, хурдны хайрцаг","items":[{"id":"s3i1","label":"Асалт, сул эргэлт","type":"check","required":false},{"id":"s3i2","label":"Утаа","type":"check","required":false},{"id":"s3i3","label":"Тос, шингэн гоожилт","type":"check","required":false},{"id":"s3i4","label":"Хурдны хайрцагны шилжилт","type":"check","required":false},{"id":"s3i5","label":"Алдааны код (OBD-II)","type":"text","required":false}]},{"id":"s4","title":"Явах эд анги, тоормос","items":[{"id":"s4i1","label":"Явах эд анги","type":"check","required":false},{"id":"s4i2","label":"Тоормос","type":"check","required":false,"positions":[{"id":"F","label":"Урд"},{"id":"R","label":"Хойд"}]},{"id":"s4i3","label":"Дугуй","type":"check","required":false,"positions":[{"id":"FL","label":"Урд зүүн"},{"id":"FR","label":"Урд баруун"},{"id":"RL","label":"Хойд зүүн"},{"id":"RR","label":"Хойд баруун"}]}]},{"id":"s5","title":"Салон, цахилгаан","items":[{"id":"s5i1","label":"Суудал, бүрээс","type":"check","required":false},{"id":"s5i2","label":"Агааржуулагч, халаагуур","type":"check","required":false},{"id":"s5i3","label":"Цахилгаан тоноглол","type":"check","required":false}]},{"id":"s6","title":"Туршилт","items":[{"id":"s6i1","label":"Туршилтын жолоодлого","type":"check","required":true},{"id":"s6i2","label":"Нэмэлт тэмдэглэл","type":"text","required":false}]}]}',
  TRUE, 2, 'system');
-- SEED END
COMMIT;

-- ---------------------------------------------------------------------------------------------------------
-- 6. Grants for the runtime login (the Django app). Nothing here is a password.
GRANT SELECT, INSERT, UPDATE, DELETE ON DG_TEMPLATES TO MACS_HR_RT;
GRANT SELECT, INSERT, UPDATE, DELETE ON DG_REPORTS TO MACS_HR_RT;
GRANT USAGE ON SEQUENCE GEN_DG_TEMPLATES_ID TO MACS_HR_RT;
GRANT USAGE ON SEQUENCE GEN_DG_REPORTS_ID TO MACS_HR_RT;
COMMIT;
