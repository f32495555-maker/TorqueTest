CREATE DATABASE IF NOT EXISTS torque_test
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;

CREATE USER IF NOT EXISTS 'torque_app'@'localhost' IDENTIFIED BY 'TorqueTest@2026';
ALTER USER 'torque_app'@'localhost' IDENTIFIED BY 'TorqueTest@2026';
GRANT ALL PRIVILEGES ON torque_test.* TO 'torque_app'@'localhost';
FLUSH PRIVILEGES;

