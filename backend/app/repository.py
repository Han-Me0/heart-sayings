from flask_mysqldb import MySQL
from .email_helper import send_review_notification

repo = MySQL()


def _language_id(cur, language):
    """Resolve the existing language name supplied by the current forms."""
    if not isinstance(language, str) or not language.strip():
        raise ValueError('Please select a language.')
    cur.execute('SELECT id FROM languages WHERE name = %s', (language.strip(),))
    row = cur.fetchone()
    if row is None:
        raise ValueError(f'Unknown language: {language}. Add it to languages first.')
    return row[0]


def get_all_ideoms():
    cur = repo.connection.cursor()
    cur.execute('''
        SELECT DISTINCT i.id, l.name AS language, i.idiom, i.meaning,
               i.idiom_translation, i.meaning_translation, i.concept_id,
               c.description AS concept_description
        FROM idioms AS i
        JOIN languages AS l ON l.id = i.language_id
        LEFT JOIN concepts AS c ON c.id = i.concept_id
        ORDER BY i.id
    ''')
    idioms = to_map(cur.fetchall())

    
    # Retrieve topic IDs and names for each idiom
    cur.execute('''
        SELECT it.idiom_id, it.topic_id, t.name
        FROM idiom_topics AS it
        JOIN topics AS t ON t.id = it.topic_id
        ORDER BY t.name
    ''')

    topic_ids_by_idiom = {}
    topic_names_by_idiom = {}

    for idiom_id, topic_id, topic_name in cur.fetchall():
        topic_ids_by_idiom.setdefault(idiom_id, []).append(topic_id)
        topic_names_by_idiom.setdefault(idiom_id, []).append(topic_name)

    for idiom in idioms:
        idiom['topic_ids'] = topic_ids_by_idiom.get(idiom['id'], [])
        idiom['topic_names'] = topic_names_by_idiom.get(idiom['id'], [])

    cur.close()
    return idioms


def get_idiom_by_id(id):
    cur = repo.connection.cursor()
    cur.execute('''
        SELECT i.id, l.name AS language, i.idiom, i.meaning,
               i.idiom_translation, i.meaning_translation, i.concept_id
        FROM idioms AS i
        JOIN languages AS l ON l.id = i.language_id
        WHERE i.id = %s
    ''', (id,))
    row = cur.fetchone()
    if not row:
        return None
    return dict(zip(('id', 'language', 'idiom', 'meaning',
                     'idiom_translation', 'meaning_translation', 'concept_id'), row))


def get_all_concepts():
    cur = repo.connection.cursor()
    cur.execute('SELECT id, description FROM concepts ORDER BY id')
    seen = set()
    result = []
    for concept_id, description in cur.fetchall():
        description = (description or '').strip()
        if description not in seen:
            seen.add(description)
            result.append({'id': concept_id, 'description': description})
    return result


def insert_suggestion(language, idiom, meaning, idiom_translation,
                      meaning_translation, concept_id=None,
                      submitted_by_name=None, submitted_by_email=None,
                      notify_user=False):
    cur = repo.connection.cursor()
    language_id = _language_id(cur, language)
    cur.execute('''
        INSERT INTO idiom_suggestions
            (language_id, idiom, meaning, idiom_translation,
             meaning_translation, concept_id, submitted_by_name,
             submitted_by_email, notify_user)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
    ''', (language_id, idiom, meaning, idiom_translation,
          meaning_translation, concept_id, submitted_by_name,
          submitted_by_email, notify_user))
    repo.connection.commit()


def get_languages():
    cur = repo.connection.cursor()
    cur.execute('SELECT name FROM languages ORDER BY name')
    return [row[0] for row in cur.fetchall()]


def get_concept_id_by_description(description):
    cur = repo.connection.cursor()
    cur.execute('''
        SELECT id FROM concepts
        WHERE LOWER(TRIM(description)) = LOWER(TRIM(%s)) LIMIT 1
    ''', (description,))
    row = cur.fetchone()
    return row[0] if row else None


def to_map(raw_idioms):
    return [dict(zip(('id', 'language', 'idiom', 'meaning',
                      'idiom_translation', 'meaning_translation',
                      'concept_id', 'concept_description'), row))
            for row in raw_idioms]


def get_pending_suggestions():
    cur = repo.connection.cursor()
    # Preserve the original tuple column order for the admin templates.
    cur.execute('''
        SELECT s.id, l.name AS language, s.idiom, s.meaning,
               s.idiom_translation, s.meaning_translation, s.concept_id,
               s.status, s.submitted_by_name, s.submitted_by_email,
               s.notify_user, s.created_at,
               CASE WHEN EXISTS (
                   SELECT 1 FROM idioms AS i
                   WHERE i.language_id = s.language_id AND i.idiom = s.idiom
               ) THEN 1 ELSE 0 END AS is_duplicate
        FROM idiom_suggestions AS s
        JOIN languages AS l ON l.id = s.language_id
        WHERE s.status = 'pending'
        ORDER BY s.created_at DESC
    ''')
    return cur.fetchall()


def approve_suggestion(id):
    cur = repo.connection.cursor()
    cur.execute('''
        SELECT language_id, idiom, meaning, idiom_translation,
               meaning_translation, concept_id, submitted_by_name,
               submitted_by_email, notify_user
        FROM idiom_suggestions
        WHERE id = %s AND status = 'pending'
        FOR UPDATE
    ''', (id,))
    row = cur.fetchone()
    if not row:
        repo.connection.rollback()
        return
    (language_id, idiom, meaning, idiom_translation, meaning_translation,
     concept_id, submitted_by_name, submitted_by_email, notify_user) = row
    try:
        cur.execute('''
            SELECT id FROM idioms
            WHERE language_id = %s AND idiom = %s LIMIT 1
        ''', (language_id, idiom))
        if cur.fetchone() is None:
            cur.execute('''
                INSERT INTO idioms
                    (language_id, idiom, meaning, idiom_translation,
                     meaning_translation, concept_id)
                VALUES (%s, %s, %s, %s, %s, %s)
            ''', (language_id, idiom, meaning, idiom_translation,
                  meaning_translation, concept_id))
            # Topic assignment is intentionally not automatic: new general
            # idioms must not all be categorized as "Heart".
        cur.execute('''
            UPDATE idiom_suggestions SET status = 'approved' WHERE id = %s
        ''', (id,))
        repo.connection.commit()
    except Exception:
        repo.connection.rollback()
        raise
    if notify_user and submitted_by_email:
        try:
            send_review_notification(submitted_by_email, submitted_by_name,
                                     idiom, 'approved')
        except Exception as exc:
            print('Approval email failed:', exc)


def reject_suggestion(id):
    cur = repo.connection.cursor()
    cur.execute('''
        SELECT idiom, submitted_by_name, submitted_by_email, notify_user
        FROM idiom_suggestions WHERE id = %s
    ''', (id,))
    row = cur.fetchone()
    if not row:
        return
    idiom, submitted_by_name, submitted_by_email, notify_user = row
    cur.execute('''
        UPDATE idiom_suggestions SET status = 'rejected' WHERE id = %s
    ''', (id,))
    repo.connection.commit()
    if notify_user and submitted_by_email:
        send_review_notification(submitted_by_email, submitted_by_name,
                                 idiom, 'rejected')



def update_idiom(id, language, idiom, meaning, idiom_translation,
                 meaning_translation, concept_id, topic_ids=None):
    cur = repo.connection.cursor()

    try:
        language_id = _language_id(cur, language)

        cur.execute('''
            UPDATE idioms
            SET language_id = %s, idiom = %s, meaning = %s,
                idiom_translation = %s, meaning_translation = %s,
                concept_id = %s
            WHERE id = %s
        ''', (
            language_id, idiom, meaning, idiom_translation,
            meaning_translation, concept_id, id
        ))

        if topic_ids is not None:
            cur.execute(
                "DELETE FROM idiom_topics WHERE idiom_id = %s",
                (id,)
            )

            for topic_id in topic_ids:
                cur.execute('''
                    INSERT INTO idiom_topics (idiom_id, topic_id)
                    VALUES (%s, %s)
                ''', (id, topic_id))

        repo.connection.commit()

    except Exception:
        repo.connection.rollback()
        raise

    finally:
        cur.close()



def delete_idiom(id):
    cur = repo.connection.cursor()
    cur.execute('DELETE FROM idioms WHERE id = %s', (id,))
    repo.connection.commit()

def get_all_topics():
    cur = repo.connection.cursor()
    try:
        cur.execute("""
            SELECT id, name, description
            FROM topics
            ORDER BY name
        """)

        return [
            {
                "id": row[0],
                "name": row[1],
                "description": row[2]
            }
            for row in cur.fetchall()
        ]
    finally:
        cur.close()


def insert_topic(name, description=None):
    name = name.strip()
    description = (description or "").strip() or None

    if not name:
        raise ValueError("Topic name is required.")

    cur = repo.connection.cursor()

    try:
        cur.execute("""
            INSERT INTO topics (name, description)
            VALUES (%s, %s)
        """, (name, description))

        repo.connection.commit()
        return cur.lastrowid

    except Exception:
        repo.connection.rollback()
        raise

    finally:
        cur.close()
