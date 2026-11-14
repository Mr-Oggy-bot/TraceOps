CREATE FUNCTION require_pending_dataset() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS (SELECT 1 FROM datasets WHERE id=NEW.dataset_id AND status='PENDING') THEN
   RAISE EXCEPTION 'dataset_not_pending';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER guard_log_insert BEFORE INSERT ON log_events FOR EACH ROW EXECUTE FUNCTION require_pending_dataset();
CREATE TRIGGER guard_incident_insert BEFORE INSERT ON incidents FOR EACH ROW EXECUTE FUNCTION require_pending_dataset();
CREATE TRIGGER guard_deployment_insert BEFORE INSERT ON deployments FOR EACH ROW EXECUTE FUNCTION require_pending_dataset();
