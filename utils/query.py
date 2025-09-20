from pymysql import connect

def get_connection():
    return connect(
        host='127.0.0.1', port=3306,
        user='root', password='Password123!',
        database='weiboarticles', autocommit=False
    )

def query(sql, params=None, qtype='no_select'):
    if params is None:
        params = ()
    elif not isinstance(params, (list, tuple)):
        params = (params,)

    try:
        conn = get_connection()
        with conn.cursor() as cursor:
            cursor.execute(sql, params)
            if qtype == 'select':
                rows = cursor.fetchall()
                conn.commit()
                return rows
            else:
                affected = cursor.rowcount
                conn.commit()
                return affected
    except Exception as e:
        conn.rollback()
        raise
    finally:
        conn.close()