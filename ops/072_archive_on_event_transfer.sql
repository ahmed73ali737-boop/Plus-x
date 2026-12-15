-- Transferring an event never transfers the original tenant's conversations.
CREATE OR REPLACE FUNCTION px_archive_departing_event() RETURNS trigger
LANGUAGE plpgsql AS '
BEGIN
    IF OLD.kind <> ''event'' THEN RETURN OLD; END IF;
    IF TG_OP = ''UPDATE'' THEN
        IF NEW.tenant_id = OLD.tenant_id AND NEW.kind = OLD.kind
           AND NEW.resource_id = OLD.resource_id THEN RETURN OLD; END IF;
    END IF;
    INSERT INTO px_tenant_chat_event_archives AS a
        (tenant_id, room_id, archived, revision, changed_at)
    SELECT tenant_id, room_id, TRUE, 1, CURRENT_TIMESTAMP::text
    FROM px_tenant_chat_event_rooms
    WHERE tenant_id = OLD.tenant_id AND event_id = OLD.resource_id
    ON CONFLICT (tenant_id, room_id) DO UPDATE
    SET archived = TRUE, revision = a.revision + 1, changed_at = excluded.changed_at;
    RETURN OLD;
END;';
CREATE OR REPLACE TRIGGER px_archive_departing_event_trigger
AFTER UPDATE OR DELETE ON px_resource_ownerships
FOR EACH ROW EXECUTE FUNCTION px_archive_departing_event();
