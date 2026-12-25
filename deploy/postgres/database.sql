-- Makes one empty database, named by the psql variable "name". Also used when restoring.
CREATE DATABASE :"name" OWNER app_owner;
REVOKE ALL ON DATABASE :"name" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"name" TO app_login;
