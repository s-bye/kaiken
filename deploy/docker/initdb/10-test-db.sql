-- The e2e suite drops and rebuilds the schema of its own database, never the main one (R-028).
create database "test-db";
