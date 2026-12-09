-- Etapa 0: uživatelé, role a auditní záznam.
-- Role: admin, obchodnik, technik, spravce_cen, vyroba, ctenar (viz app/role.py).

CREATE TABLE uzivatel (
    email               text PRIMARY KEY CHECK (email = lower(email)),
    jmeno               text NOT NULL DEFAULT '',
    role                text[] NOT NULL DEFAULT '{}',
    aktivni             boolean NOT NULL DEFAULT true,
    vytvoreno           timestamptz NOT NULL DEFAULT now(),
    posledni_prihlaseni timestamptz,
    CONSTRAINT uzivatel_role_platne CHECK (
        role <@ ARRAY['admin','obchodnik','technik','spravce_cen','vyroba','ctenar']::text[]
    )
);

-- Každá změna dat se zapisuje sem ve stejné transakci jako změna samotná.
CREATE TABLE audit (
    id        bigserial PRIMARY KEY,
    kdy       timestamptz NOT NULL DEFAULT now(),
    kdo       text NOT NULL,
    objekt    text NOT NULL,          -- např. 'uzivatel', 'material', 'kalkulace'
    objekt_id text NOT NULL,
    akce      text NOT NULL,          -- 'zalozeni', 'zmena', 'prihlaseni', ...
    stare     jsonb,
    nove      jsonb
);

CREATE INDEX audit_kdy ON audit (kdy DESC);
CREATE INDEX audit_objekt ON audit (objekt, objekt_id, kdy DESC);
