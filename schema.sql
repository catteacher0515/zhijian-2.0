CREATE TABLE IF NOT EXISTS users(
 id bigint generated always as identity primary key,
 name text unique not null, password_hash text not null,
 is_admin boolean not null default false
);
CREATE TABLE IF NOT EXISTS sources(
 code text primary key, next_at timestamptz default now(),
 last_ok timestamptz, last_attempt timestamptz, last_new timestamptz,
 failures int default 0, error text, etag text, modified text, lease text
);
CREATE TABLE IF NOT EXISTS fetch_runs(
 id bigint generated always as identity primary key, source text references sources,
 finished timestamptz default now(), outcome text, counts jsonb, elapsed_ms int
);
CREATE TABLE IF NOT EXISTS articles(
 id bigint generated always as identity primary key, identity_key text unique not null,
 source text references sources, original_url text not null,
 discovered timestamptz default now(), latest_hash text not null
);
CREATE TABLE IF NOT EXISTS revisions(
 id bigint generated always as identity primary key, article_id bigint references articles,
 title text not null, excerpt text not null, published timestamptz,
 hash text not null, created timestamptz default now(), unique(article_id,id)
);
CREATE TABLE IF NOT EXISTS discoveries(
 source text references sources, article_id bigint references articles,
 original_url text, primary key(source,article_id)
);
CREATE TABLE IF NOT EXISTS publications(
 article_id bigint primary key references articles, revision_id bigint not null,
 display_time timestamptz not null, visible_at timestamptz default now(), editor text not null,
 foreign key(article_id,revision_id) references revisions(article_id,id)
);
CREATE INDEX IF NOT EXISTS timeline ON publications(display_time desc,article_id desc);
CREATE INDEX IF NOT EXISTS versions ON revisions(article_id,id desc);
CREATE TABLE IF NOT EXISTS events(
 id bigint generated always as identity primary key, title text unique not null
);
CREATE TABLE IF NOT EXISTS facts(
 id bigint generated always as identity primary key, event_id bigint references events not null,
 headline text not null, reason text not null, edition date, editor text not null,
 unique(event_id,headline)
);
CREATE TABLE IF NOT EXISTS reports(
 fact_id bigint references facts, article_id bigint references publications,
 primary key(fact_id,article_id)
);
CREATE TABLE IF NOT EXISTS initial_history(source text references sources,identity_key text,primary key(source,identity_key));
CREATE TABLE IF NOT EXISTS read_feedback(
 owner_id bigint references users(id),
 article_id bigint references publications(article_id),
 revision_id bigint NOT NULL,
 verdict text NOT NULL CHECK(verdict IN ('worth','skip','known')),
 updated_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(owner_id,article_id),
 FOREIGN KEY(article_id,revision_id) REFERENCES revisions(article_id,id)
);

CREATE TABLE IF NOT EXISTS chinese_editions(
 revision_id bigint PRIMARY KEY REFERENCES revisions(id),
 title text NOT NULL CHECK (length(trim(title))>0),
 summary text NOT NULL CHECK (length(trim(summary))>0)
);

ALTER TABLE revisions ADD COLUMN IF NOT EXISTS focus jsonb;

ALTER TABLE publications ADD COLUMN IF NOT EXISTS owner_id bigint REFERENCES users(id);
CREATE INDEX IF NOT EXISTS personal_inbox ON publications(owner_id,visible_at DESC) WHERE owner_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS money_notes(
 owner_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
 revision_id bigint NOT NULL REFERENCES revisions ON DELETE CASCADE,
 notes jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(owner_id,revision_id)
);
