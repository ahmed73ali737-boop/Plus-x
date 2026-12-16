CREATE TABLE IF NOT EXISTS px_guest_link_generations (
    event_id VARCHAR(64) PRIMARY KEY,
    generation BIGINT NOT NULL CHECK (generation > 0)
);
CREATE OR REPLACE FUNCTION px_rotate_guest_scope() RETURNS trigger
LANGUAGE plpgsql AS '
BEGIN
    IF TG_OP = ''UPDATE'' THEN
        IF (OLD.kind,OLD.resource_id,OLD.tenant_id) = (NEW.kind,NEW.resource_id,NEW.tenant_id) THEN
            RETURN NULL;
        END IF;
    END IF;
    IF TG_OP <> ''INSERT'' AND OLD.kind = ''event'' THEN
        INSERT INTO px_guest_link_generations AS g (event_id,generation) VALUES(OLD.resource_id,1)
        ON CONFLICT (event_id) DO UPDATE SET generation=g.generation+1;
    END IF;
    IF TG_OP <> ''DELETE'' AND NEW.kind = ''event'' THEN
        IF TG_OP = ''INSERT'' OR OLD.kind <> ''event'' OR NEW.resource_id <> OLD.resource_id THEN
            INSERT INTO px_guest_link_generations AS g (event_id,generation) VALUES(NEW.resource_id,1)
            ON CONFLICT (event_id) DO UPDATE SET generation=g.generation+1;
        END IF;
    END IF;
    RETURN NULL;
END;';
CREATE OR REPLACE TRIGGER px_rotate_guest_scope_trigger
AFTER INSERT OR UPDATE OR DELETE ON px_resource_ownerships
FOR EACH ROW EXECUTE FUNCTION px_rotate_guest_scope();
