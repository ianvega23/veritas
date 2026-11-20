-- Migration 003: filings and news. published_at is how detection tells "leak" from "news".

create table feed_items (
  id           bigint generated always as identity primary key,
  source       text not null check (source in ('edgar', 'news')),
  source_id    text not null,
  published_at timestamptz not null,
  title        text not null,
  url          text,
  form_type    text,
  fetched_at   timestamptz not null default now(),
  unique (source, source_id)
);
create index feed_items_published on feed_items (published_at desc);
