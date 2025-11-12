# pyPgNotify2

Postgres Notify Tray – a minimal PyQt5 system-tray app that listens to PostgreSQL LISTEN/NOTIFY and shows a corner popup on each event.

## Features

*   **Multiple Database Support:** Configure and monitor multiple PostgreSQL databases simultaneously.
*   **Interactive Configuration:** Add, edit, and remove database connections via intuitive Qt dialogs.
*   **Persistent Settings:** Database configurations are saved to a `.env` file.
*   **Animated Toast Notifications:** Receive visually appealing, persistent notifications for each PostgreSQL event.
*   **Tray Menu Control:** Start/stop individual database listeners and access configuration options from the system tray menu.

## Installation

1.  **Clone the repository:**

    ```bash
    git clone https://github.com/your-repo/pyPgNotify2.git
    cd pyPgNotify2
    ```

2.  **Create a virtual environment and install dependencies:**

    ```bash
    python3 -m venv venv
    source venv/bin/activate
    pip install -e .
    ```

## Usage

1.  **Run the application:**

    ```bash
    python3 -m pyPgNotify2
    ```

    The application will appear as a tray icon.

2.  **Configure Databases:**

    *   Right-click the tray icon to open the menu.
    *   Select "Add Database" to add a new PostgreSQL connection.
    *   Enter a unique ID, the PostgreSQL DSN (Data Source Name), and the channel to listen to.
    *   Select "Configure Databases" to edit or remove existing connections.

    Your database configurations will be saved in a `.env` file in the application's root directory.

3.  **PostgreSQL Setup:**

    To receive notifications, your PostgreSQL database needs to send them. Here's a basic example:

    ```sql
    -- Create a function to notify on new inserts (example)
    CREATE OR REPLACE FUNCTION notify_new_post()
    RETURNS TRIGGER AS $$
    BEGIN
        PERFORM pg_notify('new_post', row_to_json(NEW)::text);
        RETURN NEW;
    END;
    $$ LANGUAGE plpgsql;

    -- Create a table (example)
    CREATE TABLE posts (
        id SERIAL PRIMARY KEY,
        title TEXT NOT NULL,
        content TEXT
    );

    -- Create a trigger to call the function on insert
    CREATE TRIGGER new_post_trigger
    AFTER INSERT ON posts
    FOR EACH ROW EXECUTE FUNCTION notify_new_post();
    ```

    When you insert a new row into the `posts` table, `pyPgNotify2` will receive a notification.

## Development

To run the application in development mode:

```bash
source venv/bin/activate
python3 pyPgNotify2.py
```

## Project Structure

*   `pyPgNotify2.py`: Main application logic.
*   `pyproject.toml`: Project metadata and dependencies.
*   `.env`: Stores database connection settings (created automatically).

## License

This project is licensed under the MIT License. See the `LICENSE` file for details.
