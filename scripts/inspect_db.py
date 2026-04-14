import sqlite3
from pprint import pprint

conn = sqlite3.connect('users.db')
conn.row_factory = sqlite3.Row
cur = conn.cursor()
print('Users:')
for row in cur.execute('SELECT id, username, email FROM users'):
    pprint(dict(row))
print('\nExpenses:')
for row in cur.execute('SELECT id, username, title, amount, category, date FROM expenses ORDER BY id DESC LIMIT 50'):
    pprint(dict(row))
conn.close()
