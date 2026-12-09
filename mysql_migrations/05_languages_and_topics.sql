-- 05_languages_and_topics.sql — MySQL 8+
-- Run after 01–04 on an UNMIGRATED database. Back up first.
-- Run once only. Do not rerun after migrating the database.
-- This script deliberately STOPS on unmapped languages or duplicate idioms;
-- resolve those manually instead of silently deleting user data.
SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS languages (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(100) NOT NULL UNIQUE,
  code VARCHAR(10) NOT NULL UNIQUE,
  native_name VARCHAR(100) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT INTO languages (name, code, native_name) VALUES
 ('English','en','English'), ('German','de','Deutsch'),
 ('Swedish','sv','Svenska'), ('Ukrainian','uk','Українська'),
 ('Arabic','ar','العربية')
ON DUPLICATE KEY UPDATE native_name=VALUES(native_name);

CREATE TABLE IF NOT EXISTS topics (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(100) NOT NULL UNIQUE,
  description VARCHAR(255) NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT INTO topics (name, description)
VALUES ('Heart', 'Idioms and expressions related to the heart.')
ON DUPLICATE KEY UPDATE description=VALUES(description);

CREATE TABLE IF NOT EXISTS idiom_topics (
  idiom_id INT NOT NULL,
  topic_id INT NOT NULL,
  PRIMARY KEY (idiom_id, topic_id),
  CONSTRAINT fk_idiom_topics_idioms FOREIGN KEY (idiom_id)
    REFERENCES idioms(id) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_idiom_topics_topics FOREIGN KEY (topic_id)
    REFERENCES topics(id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

DROP PROCEDURE IF EXISTS migrate_languages_and_topics;
DELIMITER $$
CREATE PROCEDURE migrate_languages_and_topics()
BEGIN
  DECLARE v_count BIGINT DEFAULT 0;

  -- idioms: add, populate and validate language_id
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='idioms' AND COLUMN_NAME='language_id') THEN
    ALTER TABLE idioms ADD COLUMN language_id INT NULL AFTER id;
  END IF;

  IF EXISTS (SELECT 1 FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='idioms' AND COLUMN_NAME='language') THEN
    UPDATE idioms i JOIN languages l
      ON CONVERT(i.language USING utf8mb4) COLLATE utf8mb4_unicode_ci = l.name
    SET i.language_id=l.id
    WHERE i.language_id IS NULL;
  END IF;

  SELECT COUNT(*) INTO v_count FROM idioms WHERE language_id IS NULL;
  IF v_count > 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Unmapped idioms languages: inspect rows before continuing';
  END IF;

  -- suggestions: add, populate and validate language_id
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='idiom_suggestions' AND COLUMN_NAME='language_id') THEN
    ALTER TABLE idiom_suggestions ADD COLUMN language_id INT NULL AFTER id;
  END IF;

  IF EXISTS (SELECT 1 FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='idiom_suggestions' AND COLUMN_NAME='language') THEN
    UPDATE idiom_suggestions s JOIN languages l
      ON CONVERT(s.language USING utf8mb4) COLLATE utf8mb4_unicode_ci = l.name
    SET s.language_id=l.id
    WHERE s.language_id IS NULL;
  END IF;

  SELECT COUNT(*) INTO v_count FROM idiom_suggestions WHERE language_id IS NULL;
  IF v_count > 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Unmapped suggestion languages: inspect rows before continuing';
  END IF;

  -- Never discard duplicate rows automatically; inspect and merge first.
  SELECT COUNT(*) INTO v_count FROM (
    SELECT language_id, idiom, meaning FROM idioms
    GROUP BY language_id, idiom, meaning HAVING COUNT(*) > 1
  ) duplicates;
  IF v_count > 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Duplicate idioms: merge manually before continuing';
  END IF;

  -- Preserve all existing heart idioms as a topic.
  INSERT IGNORE INTO idiom_topics (idiom_id, topic_id)
    SELECT i.id, t.id FROM idioms i JOIN topics t ON t.name='Heart';

  IF NOT EXISTS (SELECT 1 FROM information_schema.KEY_COLUMN_USAGE
    WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='idioms'
      AND COLUMN_NAME='language_id' AND REFERENCED_TABLE_NAME='languages') THEN
    ALTER TABLE idioms ADD CONSTRAINT fk_idioms_languages
      FOREIGN KEY (language_id) REFERENCES languages(id)
      ON DELETE RESTRICT ON UPDATE CASCADE;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM information_schema.KEY_COLUMN_USAGE
    WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='idiom_suggestions'
      AND COLUMN_NAME='language_id' AND REFERENCED_TABLE_NAME='languages') THEN
    ALTER TABLE idiom_suggestions ADD CONSTRAINT fk_idiom_suggestions_languages
      FOREIGN KEY (language_id) REFERENCES languages(id)
      ON DELETE RESTRICT ON UPDATE CASCADE;
  END IF;

  -- If the old named index exists on the text column, remove it.
  IF EXISTS (SELECT 1 FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='idioms'
      AND INDEX_NAME='uq_idioms_unique' AND COLUMN_NAME='language') THEN
    ALTER TABLE idioms DROP INDEX uq_idioms_unique;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='idioms'
      AND INDEX_NAME='uq_idioms_unique') THEN
    ALTER TABLE idioms ADD CONSTRAINT uq_idioms_unique
      UNIQUE (language_id, idiom, meaning);
  END IF;

  ALTER TABLE idioms MODIFY language_id INT NOT NULL;
  ALTER TABLE idiom_suggestions MODIFY language_id INT NOT NULL;

  IF EXISTS (SELECT 1 FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='idioms' AND COLUMN_NAME='language') THEN
    ALTER TABLE idioms DROP COLUMN language;
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='idiom_suggestions' AND COLUMN_NAME='language') THEN
    ALTER TABLE idiom_suggestions DROP COLUMN language;
  END IF;
END$$
DELIMITER ;

CALL migrate_languages_and_topics();
DROP PROCEDURE migrate_languages_and_topics;

-- Verification
SELECT l.name AS language, COUNT(*) AS idiom_count
FROM idioms i JOIN languages l ON i.language_id=l.id
GROUP BY l.id, l.name ORDER BY l.name;
SELECT t.name AS topic, COUNT(it.idiom_id) AS idiom_count
FROM topics t LEFT JOIN idiom_topics it ON it.topic_id=t.id
GROUP BY t.id, t.name;
