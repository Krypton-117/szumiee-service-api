-- Apply to a fresh zhuogong_dev database as its owner in a single transaction.
CREATE SCHEMA zg;
SET search_path = zg, pg_catalog;

CREATE DOMAIN argon2id_phc AS text CHECK (VALUE ~ '^\$argon2id\$v=19\$m=[1-9][0-9]*,t=[1-9][0-9]*,p=[1-9][0-9]*\$[A-Za-z0-9+/]{11,}\$[A-Za-z0-9+/]{22,}$');
CREATE DOMAIN epoch_ms AS bigint CHECK (VALUE >= 0);
CREATE DOMAIN list_pos AS integer CHECK (VALUE > 0);

CREATE TABLE account (
  account_id text PRIMARY KEY, username text NOT NULL UNIQUE, password_hash argon2id_phc NOT NULL,
  name text NOT NULL, avatar text, school text NOT NULL, major text NOT NULL, grade text NOT NULL,
  student_number text, department text NOT NULL, training_status text NOT NULL, engineer_level text NOT NULL,
  roles text[] NOT NULL CHECK (array_position(roles,NULL) IS NULL AND roles <@ ARRAY['student','ta','mgmt']::text[]),
  route_id text NOT NULL, theme text NOT NULL CHECK (theme IN ('light','dark')),
  layout text NOT NULL CHECK (layout IN ('standard','wide')),
  notify_master boolean NOT NULL, notify_forum boolean NOT NULL, notify_learning boolean NOT NULL, notify_agent boolean NOT NULL
);
CREATE TABLE account_profile_extension (
  account_id text PRIMARY KEY REFERENCES account(account_id) ON DELETE CASCADE,
  affiliation text CHECK (affiliation IN ('training_camp','association')),
  association_status text,
  camp_periods integer[],
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE admin_account (
  admin_account_id text PRIMARY KEY, name text NOT NULL, account text NOT NULL UNIQUE,
  password_hash argon2id_phc NOT NULL, role text NOT NULL CHECK (role IN ('super_admin','admin'))
);
CREATE TABLE course (
  course_id text PRIMARY KEY, name text NOT NULL, level text NOT NULL, description text, status text NOT NULL,
  created_by text NOT NULL REFERENCES account, created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
  teacher_id text REFERENCES account
);
CREATE TABLE course_cohort (
  course_id text REFERENCES course, cohort_id text NOT NULL, pos list_pos NOT NULL,
  PRIMARY KEY(course_id,cohort_id), UNIQUE(course_id,pos)
);
CREATE TABLE route (
  route_id text PRIMARY KEY, name text NOT NULL, level text NOT NULL, description text, status text NOT NULL,
  created_by text NOT NULL REFERENCES account, created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
  period text NOT NULL, UNIQUE(route_id,period)
);
ALTER TABLE account ADD FOREIGN KEY(route_id) REFERENCES route DEFERRABLE INITIALLY DEFERRED;
CREATE TABLE route_course (
  route_id text NOT NULL, pos list_pos NOT NULL, course_id text NOT NULL, period text NOT NULL,
  PRIMARY KEY(route_id,pos), FOREIGN KEY(route_id,period) REFERENCES route(route_id,period),
  FOREIGN KEY(course_id,period) REFERENCES course_cohort(course_id,cohort_id)
);
CREATE TABLE course_material (
  course_id text REFERENCES course, pos list_pos, name text NOT NULL, oss_key text, url text,
  access_ciphertext text CHECK (access_ciphertext ~ '^gAAAA[A-Za-z0-9_=-]{80,}$'),
  PRIMARY KEY(course_id,pos), CHECK (nullif(btrim(oss_key),'') IS NOT NULL OR nullif(btrim(url),'') IS NOT NULL)
);
CREATE TABLE chapter (
  course_id text REFERENCES course, chapter_id text, pos list_pos NOT NULL, name text NOT NULL, no text NOT NULL,
  PRIMARY KEY(course_id,chapter_id), UNIQUE(course_id,pos)
);
CREATE TABLE task (
  course_id text, chapter_id text, task_id text, pos list_pos NOT NULL, name text NOT NULL, description text,
  estimated_minutes integer NOT NULL CHECK (estimated_minutes > 0 AND estimated_minutes % 30 = 0),
  counts_toward_progress boolean NOT NULL, no text NOT NULL,
  PRIMARY KEY(course_id,chapter_id,task_id), UNIQUE(course_id,chapter_id,pos),
  FOREIGN KEY(course_id,chapter_id) REFERENCES chapter
);
CREATE TABLE teaching_assignment (
  account_id text REFERENCES account, course_id text REFERENCES course, started_at timestamptz NOT NULL,
  PRIMARY KEY(account_id,course_id)
);
CREATE TABLE assignment (
  assignment_id text PRIMARY KEY, course_id text NOT NULL REFERENCES course, name text NOT NULL, description text,
  pdf_original_name text NOT NULL, pdf_oss_key text NOT NULL, ppt_required boolean NOT NULL,
  repository_required boolean NOT NULL, video_required boolean NOT NULL, student_pdf_required boolean,
  status text NOT NULL, created_by text NOT NULL REFERENCES account, created_at timestamptz NOT NULL,
  steps text[] NOT NULL CHECK (cardinality(steps)=4 AND array_position(steps,NULL) IS NULL), UNIQUE(assignment_id,course_id)
);
CREATE TABLE grading_criterion (
  assignment_id text REFERENCES assignment, criterion_id text, pos list_pos NOT NULL, name text NOT NULL,
  max_score numeric NOT NULL CHECK (max_score <> 'NaN'::numeric), items text[] NOT NULL CHECK(array_position(items,NULL) IS NULL),
  PRIMARY KEY(assignment_id,criterion_id), UNIQUE(assignment_id,pos), UNIQUE(assignment_id,criterion_id,max_score)
);
CREATE TABLE submission (
  submission_id text PRIMARY KEY, assignment_id text NOT NULL, course_id text NOT NULL, student_account_id text NOT NULL REFERENCES account,
  status text NOT NULL, ppt_original_name text, ppt_oss_key text, repository_url text,
  video_original_name text, video_oss_key text, student_pdf_original_name text, student_pdf_oss_key text,
  saved_at timestamptz, submitted_at timestamptz, passed_at timestamptz,
  UNIQUE(assignment_id,student_account_id), UNIQUE(submission_id,student_account_id,course_id), UNIQUE(submission_id,assignment_id),
  FOREIGN KEY(assignment_id,course_id) REFERENCES assignment(assignment_id,course_id),
  CHECK ((ppt_original_name IS NULL)=(ppt_oss_key IS NULL)), CHECK ((video_original_name IS NULL)=(video_oss_key IS NULL)),
  CHECK ((student_pdf_original_name IS NULL)=(student_pdf_oss_key IS NULL))
);
CREATE TABLE enrollment (
  account_id text REFERENCES account, course_id text REFERENCES course, completed boolean NOT NULL,
  submission_id text, assistant_account_id text REFERENCES account, started_at timestamptz, finished_at timestamptz,
  PRIMARY KEY(account_id,course_id), FOREIGN KEY(submission_id,account_id,course_id) REFERENCES submission(submission_id,student_account_id,course_id)
);
CREATE TABLE chapter_completion (
  account_id text, course_id text, chapter_id text, completed boolean NOT NULL,
  PRIMARY KEY(account_id,course_id,chapter_id), FOREIGN KEY(account_id,course_id) REFERENCES enrollment,
  FOREIGN KEY(course_id,chapter_id) REFERENCES chapter
);
CREATE TABLE material_review (
  submission_id text PRIMARY KEY REFERENCES submission, reviewer_account_id text NOT NULL REFERENCES account,
  result text NOT NULL, comment text, reviewed_at timestamptz NOT NULL, reviewer_name text
);
CREATE TABLE presentation_schedule (
  submission_id text PRIMARY KEY REFERENCES submission, scheduled_at timestamptz NOT NULL, batch text NOT NULL,
  presentation_ta_account_id text REFERENCES account, published boolean NOT NULL, published_at timestamptz,
  published_by text REFERENCES account, batch_id text, schedule_slot text, presentation_ta_name text
);
CREATE TABLE presentation_result (
  submission_id text PRIMARY KEY REFERENCES submission, reviewer_account_id text NOT NULL REFERENCES account,
  comment text, result text NOT NULL, completed_at timestamptz NOT NULL
);
CREATE TABLE criterion_score (
  submission_id text REFERENCES presentation_result, assignment_id text NOT NULL, criterion_id text, pos list_pos NOT NULL,
  score numeric NOT NULL, max_score numeric NOT NULL, PRIMARY KEY(submission_id,criterion_id), UNIQUE(submission_id,pos),
  FOREIGN KEY(submission_id,assignment_id) REFERENCES submission(submission_id,assignment_id),
  FOREIGN KEY(assignment_id,criterion_id,max_score) REFERENCES grading_criterion(assignment_id,criterion_id,max_score) ON UPDATE CASCADE,
  CHECK (score <> 'NaN'::numeric AND score <= max_score)
);
CREATE TABLE flow_record (
  submission_id text REFERENCES submission, pos list_pos, action text NOT NULL, operator_account_id text NOT NULL REFERENCES account,
  occurred_at timestamptz NOT NULL, comment text, result text, details jsonb CHECK(jsonb_typeof(details)='object'),
  PRIMARY KEY(submission_id,pos)
);
CREATE TABLE badge (
  badge_id text PRIMARY KEY, name text NOT NULL, type text NOT NULL CHECK(type IN ('activity','project','study')),
  image_url text NOT NULL, intro text NOT NULL
);
CREATE TABLE badge_award (
  badge_award_id text PRIMARY KEY, badge_id text NOT NULL REFERENCES badge, owner_id text NOT NULL REFERENCES account,
  awarded_at epoch_ms NOT NULL, operator_id text NOT NULL REFERENCES admin_account, UNIQUE(badge_id,owner_id)
);
CREATE TABLE certification (
  certification_id text PRIMARY KEY, student_id text NOT NULL REFERENCES account,
  level text NOT NULL CHECK(level IN ('初阶','中阶','高阶','卓越')), submitted_at epoch_ms,
  minister_id text, minister_name text, minister_at epoch_ms, admin_id text REFERENCES admin_account, admin_name text,
  admin_at epoch_ms, cert_url text, status text NOT NULL CHECK(status IN ('submitted','minister_approved','processing','rejected','passed')),
  reject_reason text CHECK(reject_reason IS NULL OR reject_reason ~ '[^[:space:]]'), rejected_by text, rejected_at epoch_ms, granted_at timestamptz,
  CHECK ((minister_id IS NULL)=(minister_name IS NULL)), CHECK ((admin_id IS NULL)=(admin_name IS NULL)),
  CHECK(status<>'rejected' OR (reject_reason IS NOT NULL AND rejected_by IS NOT NULL AND rejected_at IS NOT NULL)),
  CHECK(status<>'passed' OR nullif(btrim(cert_url),'') IS NOT NULL)
);
CREATE TABLE admin_badge_award_meta (
  badge_award_id text PRIMARY KEY REFERENCES badge_award(badge_award_id) ON DELETE CASCADE,
  reason text
);
CREATE TABLE message (
  id text PRIMARY KEY CHECK(left(id,4)='msg_'), title text NOT NULL, content text NOT NULL, sender_id text NOT NULL, sent_at numeric NOT NULL
);
CREATE TABLE received_message (
  account_id text REFERENCES account, message_id text REFERENCES message, is_read boolean NOT NULL, is_deleted boolean NOT NULL,
  PRIMARY KEY(account_id,message_id)
);
CREATE TABLE plan (
  id text PRIMARY KEY CHECK(left(id,5)='plan_'), account_id text NOT NULL REFERENCES account,
  level text NOT NULL CHECK(level IN ('year','month','week','today')), content text NOT NULL, date date NOT NULL
);
CREATE TABLE todo (
  id text PRIMARY KEY CHECK(left(id,5)='todo_'), account_id text NOT NULL, content text NOT NULL, done boolean NOT NULL,
  task_id text CHECK (task_id IS NULL OR task_id <> '')
);
CREATE INDEX ON plan(account_id,date);
CREATE INDEX ON message(sent_at DESC);
CREATE INDEX ON todo(account_id);
CREATE INDEX ON route_course(course_id);
CREATE INDEX ON certification(student_id);
CREATE INDEX ON badge_award(owner_id);
CREATE INDEX ON submission(student_account_id);
CREATE INDEX ON assignment(course_id);
CREATE VIEW course_summary AS
 SELECT c.course_id,count(ch.chapter_id)::integer AS chapter_count,
 coalesce(array_agg(ch.name ORDER BY ch.pos) FILTER(WHERE ch.chapter_id IS NOT NULL),'{}'::text[]) AS chapter_titles
 FROM course c LEFT JOIN chapter ch USING(course_id) GROUP BY c.course_id;
CREATE VIEW route_summary AS
 SELECT r.route_id,count(rc.course_id)::integer AS course_count,
 coalesce(array_agg(c.name ORDER BY rc.pos) FILTER(WHERE rc.course_id IS NOT NULL),'{}'::text[]) AS course_titles
 FROM route r LEFT JOIN route_course rc USING(route_id) LEFT JOIN course c USING(course_id) GROUP BY r.route_id;
CREATE VIEW account_badges AS SELECT owner_id AS account_id,badge_id,badge_award_id FROM badge_award;
CREATE VIEW account_certifications AS SELECT student_id AS account_id,certification_id,level,(status='passed') AS granted,
 granted_at,CASE WHEN status='passed' THEN admin_name END AS approved_by_name, cert_url AS certificate FROM certification;
-- Only lifecycle transitions explicitly enumerated in the certification source.
CREATE FUNCTION certification_transition() RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
  IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
     (OLD.status='submitted' AND NEW.status IN ('minister_approved','rejected')) OR
     (OLD.status='minister_approved' AND NEW.status IN ('processing','rejected')) OR
     (OLD.status='processing' AND NEW.status IN ('passed','rejected'))
  ) THEN
    RAISE EXCEPTION 'invalid certification transition' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION certification_transition() FROM PUBLIC;
CREATE TRIGGER certification_state BEFORE UPDATE OF status ON certification
FOR EACH ROW EXECUTE FUNCTION certification_transition();

-- Runtime/session support used by the profile-only service.
ALTER TABLE zg.account ADD COLUMN IF NOT EXISTS session_id uuid;

-- Optional local progress facts. The profile page only reads these rows; the
-- write endpoints remain outside this profile-only delivery slice.
CREATE TABLE IF NOT EXISTS zg.task_progress (
    account_id text NOT NULL REFERENCES zg.account(account_id) ON DELETE CASCADE,
    course_id text NOT NULL,
    chapter_id text NOT NULL,
    task_id text NOT NULL,
    done boolean NOT NULL DEFAULT false,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (account_id, course_id, chapter_id, task_id),
    FOREIGN KEY (course_id, chapter_id, task_id)
        REFERENCES zg.task(course_id, chapter_id, task_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS zg.chapter_revision (
    account_id text NOT NULL REFERENCES zg.account(account_id) ON DELETE CASCADE,
    course_id text NOT NULL,
    chapter_id text NOT NULL,
    version integer NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, course_id, chapter_id),
    FOREIGN KEY (course_id, chapter_id)
        REFERENCES zg.chapter(course_id, chapter_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_task_progress_account
    ON zg.task_progress (account_id, course_id, chapter_id);

-- Profile/settings extensions. Keep these statements idempotent for upgraded local volumes.
ALTER TABLE account ADD COLUMN IF NOT EXISTS notification_updated_at timestamptz;
ALTER TABLE account_profile_extension ADD COLUMN IF NOT EXISTS identity_label text;
ALTER TABLE account_profile_extension ADD COLUMN IF NOT EXISTS camp_year integer CHECK (camp_year IS NULL OR camp_year BETWEEN 1900 AND 2200);
ALTER TABLE account_profile_extension ADD COLUMN IF NOT EXISTS classroom text;
ALTER TABLE account_profile_extension ADD COLUMN IF NOT EXISTS seat_number text;

CREATE TABLE IF NOT EXISTS association_profile (
  profile_id text PRIMARY KEY,
  name text,
  summary text,
  description text,
  contact text,
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS account_model_api_config (
  account_id text PRIMARY KEY REFERENCES account(account_id) ON DELETE CASCADE,
  provider text NOT NULL CHECK (provider IN ('openai','deepseek','openai_compatible')),
  model text NOT NULL,
  base_url text,
  api_key_ciphertext text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- Personal page structures are intentionally empty until their corresponding business sources are populated.

CREATE TABLE IF NOT EXISTS zg.learning_route_release (
  route_id text PRIMARY KEY REFERENCES zg.route(route_id) ON DELETE CASCADE,
  published_updated_at timestamptz NOT NULL,
  snapshot jsonb NOT NULL CHECK (jsonb_typeof(snapshot) = 'object')
);

CREATE TABLE IF NOT EXISTS zg.certification_application_material (
  certification_id text NOT NULL REFERENCES zg.certification(certification_id) ON DELETE CASCADE,
  student_id text NOT NULL REFERENCES zg.account(account_id) ON DELETE CASCADE,
  course_id text NOT NULL REFERENCES zg.course(course_id),
  submission_id text REFERENCES zg.submission(submission_id),
  PRIMARY KEY (certification_id, course_id),
  UNIQUE (certification_id, student_id, course_id)
);
CREATE INDEX IF NOT EXISTS ix_certification_application_material_student
  ON zg.certification_application_material (student_id, certification_id);

CREATE TABLE IF NOT EXISTS zg.achievement_project (
  project_id text PRIMARY KEY,
  name text NOT NULL,
  summary text,
  status text NOT NULL CHECK (status IN ('active', 'completed', 'unknown')),
  started_at timestamptz,
  completed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS zg.project_member (
  project_id text NOT NULL REFERENCES zg.achievement_project(project_id) ON DELETE CASCADE,
  account_id text NOT NULL REFERENCES zg.account(account_id) ON DELETE CASCADE,
  role text,
  PRIMARY KEY (project_id, account_id)
);
CREATE INDEX IF NOT EXISTS ix_project_member_account ON zg.project_member (account_id);

CREATE TABLE IF NOT EXISTS zg.chat_session (
  id text PRIMARY KEY,
  account_id text NOT NULL REFERENCES zg.account(account_id) ON DELETE CASCADE,
  title text NOT NULL CHECK (length(btrim(title)) > 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  CHECK (length(btrim(id)) > 0)
);
CREATE INDEX IF NOT EXISTS ix_chat_session_account_updated
  ON zg.chat_session (account_id, updated_at);

CREATE TABLE IF NOT EXISTS zg.chat_message (
  message_id text PRIMARY KEY,
  session_id text NOT NULL REFERENCES zg.chat_session(id) ON DELETE CASCADE,
  role text NOT NULL CHECK (role IN ('user', 'assistant')),
  text text NOT NULL CHECK (length(btrim(text)) > 0),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_chat_message_session_created
  ON zg.chat_message (session_id, created_at);

-- Per-account AI context. It survives logout; explicit user clearing removes all rows.
CREATE TABLE IF NOT EXISTS zg.account_ai_context (
  conversation_id text PRIMARY KEY,
  account_id text NOT NULL REFERENCES zg.account(account_id) ON DELETE CASCADE,
  messages jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(messages) = 'array'),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_account_ai_context_account_updated
  ON zg.account_ai_context (account_id, updated_at);
