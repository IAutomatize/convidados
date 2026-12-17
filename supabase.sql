-- Lista compartilhada de convidados e padrinhos (rodar uma vez no SQL Editor do Supabase).
-- Cada linha é um grupo: pessoa individual, casal ou família, com os lugares que ocupa.
-- Acesso aberto: quem tem o link do site pode ver, incluir, mover e remover.

create table if not exists public.casamento_convidados (
  id text primary key check (char_length(id) between 4 and 40),
  tipo text not null check (tipo in ('g', 'p')),          -- g = convidado sentado, p = padrinho no altar
  dados jsonb not null check (pg_column_size(dados) < 8000),
  criado_em timestamptz not null default now(),
  atualizado_em timestamptz not null default now()
);

alter table public.casamento_convidados enable row level security;

drop policy if exists "ler lista" on public.casamento_convidados;
drop policy if exists "incluir na lista" on public.casamento_convidados;
drop policy if exists "alterar lista" on public.casamento_convidados;
drop policy if exists "remover da lista" on public.casamento_convidados;
create policy "ler lista" on public.casamento_convidados for select to anon, authenticated using (true);
create policy "incluir na lista" on public.casamento_convidados for insert to anon, authenticated with check (true);
create policy "alterar lista" on public.casamento_convidados for update to anon, authenticated using (true) with check (true);
create policy "remover da lista" on public.casamento_convidados for delete to anon, authenticated using (true);
grant select, insert, update, delete on public.casamento_convidados to anon, authenticated;

-- no máximo 300 grupos, para ninguém lotar o banco
create or replace function public.casamento_limite() returns trigger
language plpgsql set search_path = '' as $$
begin
  if (select count(*) from public.casamento_convidados) >= 300 then
    raise exception 'lista cheia';
  end if;
  return new;
end $$;
drop trigger if exists casamento_limite on public.casamento_convidados;
create trigger casamento_limite before insert on public.casamento_convidados
  for each row execute function public.casamento_limite();

create or replace function public.casamento_toque() returns trigger
language plpgsql set search_path = '' as $$
begin
  new.atualizado_em = now();
  return new;
end $$;
drop trigger if exists casamento_toque on public.casamento_convidados;
create trigger casamento_toque before update on public.casamento_convidados
  for each row execute function public.casamento_toque();

-- avisa os aparelhos abertos a cada mudança (Realtime)
do $$ begin
  if not exists (select 1 from pg_publication_tables where pubname = 'supabase_realtime' and tablename = 'casamento_convidados') then
    alter publication supabase_realtime add table public.casamento_convidados;
  end if;
end $$;

-- Planejamento: dados do casamento, tarefas, gastos, fornecedores, cronograma do dia e notas.
create table if not exists public.casamento_planejamento (
  id text primary key check (char_length(id) between 4 and 40),
  tipo text not null check (tipo in ('config', 'tarefa', 'gasto', 'fornecedor', 'dia', 'nota')),
  dados jsonb not null check (pg_column_size(dados) < 16000),
  criado_em timestamptz not null default now(),
  atualizado_em timestamptz not null default now()
);
alter table public.casamento_planejamento enable row level security;
create policy "ler plano" on public.casamento_planejamento for select to anon, authenticated using (true);
create policy "incluir no plano" on public.casamento_planejamento for insert to anon, authenticated with check (true);
create policy "alterar plano" on public.casamento_planejamento for update to anon, authenticated using (true) with check (true);
create policy "remover do plano" on public.casamento_planejamento for delete to anon, authenticated using (true);
grant select, insert, update, delete on public.casamento_planejamento to anon, authenticated;
create or replace function public.plano_limite() returns trigger
language plpgsql set search_path = '' as $$
begin
  if (select count(*) from public.casamento_planejamento) >= 1500 then
    raise exception 'plano cheio';
  end if;
  return new;
end $$;
create trigger plano_limite before insert on public.casamento_planejamento for each row execute function public.plano_limite();
create trigger plano_toque before update on public.casamento_planejamento for each row execute function public.casamento_toque();
alter publication supabase_realtime add table public.casamento_planejamento;
