-- 010 — price, free, and how often it repeats.
--
-- Run this whole file once in Supabase → SQL Editor → New query → Run. Safe to
-- run twice. Until it has run, the form's new fields are rejected by PostgREST
-- (it refuses columns a table does not have), so run it before deploying.
--
-- WHY: the form asked for a title, a date and a place, and then the site had to
-- guess the two things a person most often wants to know next — what it costs,
-- and whether it is on again. "Every Wednesday" was only ever picked up when a
-- submitter happened to write it into the free-text note.

-- 1) Price, as written. Deliberately text and not a number: "12 €", "8–15 €",
--    "on the door" and "free for under-12s" are all real answers, and rounding
--    them into a decimal loses the only part a reader cares about.
alter table public.submissions add column if not exists price text;
alter table public.submissions drop constraint if exists price_len;
alter table public.submissions add constraint price_len
  check (price is null or char_length(price) <= 80);

-- 2) Free. Separate from price rather than price = '0', so the Free pill on the
--    site means someone said so, not that a parser read a zero.
alter table public.submissions add column if not exists free boolean not null default false;

-- 3) A free event cannot also have a price. The form disables the price box
--    when free is ticked; this is the same rule where it cannot be bypassed.
alter table public.submissions drop constraint if exists free_has_no_price;
alter table public.submissions add constraint free_has_no_price
  check (not (free and price is not null));

-- 4) How often it repeats.
alter table public.submissions add column if not exists repeat text not null default 'none';
alter table public.submissions drop constraint if exists repeat_known;
alter table public.submissions add constraint repeat_known
  check (repeat in ('none', 'weekly', 'monthly'));

-- 5) Anything that repeats must say when the run ends, or the site has no way
--    to know how long to list it and would show it for ever.
alter table public.submissions drop constraint if exists repeat_needs_end;
alter table public.submissions add constraint repeat_needs_end
  check (repeat = 'none' or end_date is not null);
