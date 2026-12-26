-- Goes up each time a worker takes the job. Only the worker with the newest number may save.
ALTER TABLE job ADD COLUMN lease int NOT NULL DEFAULT 0;
