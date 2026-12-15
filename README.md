# LIBRA – Library Management System

A small library system built with Django and MySQL/MariaDB. Librarians log in to manage books, members, loans and ratings. Members log in to see their own loans, ratings and recommendations. The app recommends books using a content-based model trained on the goodbooks-10k dataset.

## Features

- **Landing page** at `/`: a public front page that introduces LIBRA and links to the login.
- **Books**: list with search (title/author), genre and year filters, and sorting (most popular first, highest rated, newest, title); add, view, edit, delete.
- **Members**: list with search; add, view, edit, delete. A librarian can give a member a login, set a new password for it, or remove it.
- **Loans**: lend a book (due in 14 days by default), return it, change the due date, delete. Borrowing takes a copy off the shelf and returning puts it back. Borrowing is blocked when no copies are left.
- **Overdue list**: loans still out after their due date.
- **Ratings**: a member's 1–5 rating for a book they borrowed, one per member and book.
- **Recommendations**: "Similar books" on each book page, and "Recommended for this member" on each member page.
- **Can't decide?**: a four-question taste quiz (genres, standalone or series, when it was written, bestseller or hidden gem). A machine learning model picks the books the reader is most likely to rate 4–5 stars. "Show me others" goes through up to 25 picks, five at a time. Every quiz and its picks are saved as history. Members take it themselves; librarians take it with a member at the desk (or with no member) and see everyone's history.
- **Dashboard**: counts of books, members, active and overdue loans, the 5 most borrowed books and the latest "Can't decide?" suggestions.
- **Member portal** at `/my/`, with its own sidebar:
  - **My dashboard**: books on loan, their ratings, "For You" (their latest "Can't decide?" results) and "Recommendations".
  - **My loans** (`/my/loans/`): books on loan now, plus every book they've returned.
  - **Due dates** (`/my/dues/`): books still out, grouped into overdue, due in the next 3 days, and due later. The sidebar badge counts the member's own overdue books.
  - **Browse books**: a catalogue they can search, sort and filter by genre (the same genres as "Can't decide?"), and book pages showing availability, genres and similar books.
  - **Can't decide?** (`/my/cant-decide/`): the taste quiz, its suggestions, and "For You", every suggestion they were given.

### Who can log in

Everyone uses the same login page, at `/accounts/login/`. It has two steps: first your email or username, then your password.

- **Librarians** are Django staff users (`is_staff`). They log in with their username. After logging in they land on the dashboard at `/dashboard/`, and they can open every page.
- **Members** can't sign themselves up: a librarian gives them a login. Open the member's page, click **Give login**, and enter the member's email. That's all the librarian types: the login has no password yet, and the member page shows "Login not set up yet".

  The first time the member logs in, they enter that email. LIBRA emails it a 6-digit code (this proves the address is theirs), the member enters the code, then chooses a password and confirms it. Their account is ready and they're logged in. From then on they log in with their email and password.

  The code works for 10 minutes and for 5 wrong tries, and a new one can be sent once a minute. Codes are stored hashed in the database, so these limits hold in every browser. Until the member has set up their account, the librarian can change the email (a code sent to the old address stops working) or remove the login. See [Sending email](#sending-email) to set up the emails.

  After logging in, members land on `/my/`. They see only their own loans and ratings, never another member's, and get a "no access" page if they open a librarian page. Lending, returns and ratings still happen at the front desk.

The login page never says whether an account exists: an unknown email gets the password step too, and then "That password didn't match".

Both kinds of user can change their own password from **Change password** in the sidebar. If a member forgets theirs, a librarian can set a new one from the member's **Login** page. Deleting a member also deletes their login.

## Requirements

- Python 3.12 or newer (developed on 3.14)
- MySQL 8.4+ or MariaDB 10.6+ (developed on MariaDB 12.3). XAMPP's bundled MariaDB 10.4 is too old for Django 6.1.
- A free Kaggle account, to download the dataset

## Setup

Commands below are for Windows (Command Prompt or PowerShell). On macOS or Linux, use `source .venv/bin/activate` instead of `.venv\Scripts\activate`.

### 1. Get the code and install packages

```bash
git clone https://github.com/Jeoff1/LIBRA.git
cd LIBRA
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Create the database

Open the MySQL/MariaDB client as `root` (for example **MySQL Client (MariaDB 12.3 (x64))** from the Start menu) and run, choosing your own password:

```sql
CREATE DATABASE library_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'libra_user'@'localhost' IDENTIFIED BY 'choose-a-password';
GRANT ALL PRIVILEGES ON library_db.* TO 'libra_user'@'localhost';
GRANT ALL PRIVILEGES ON test_library_db.* TO 'libra_user'@'localhost';
FLUSH PRIVILEGES;
```

The `test_library_db` grant lets `manage.py test` create its temporary test database.

### 3. Create the `.env` file

Copy `.env.example` to `.env`:

```bash
copy .env.example .env
```

Then fill it in:

- `DJANGO_SECRET_KEY`: generate one with
  `python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"`
- `DB_USER` / `DB_PASSWORD`: the user and password from step 2.

`.env` holds passwords, so it is ignored by git. Never commit it.

### 4. Download the dataset into `data/`

The dataset isn't in the repository (about 40 MB unzipped), so each computer downloads it once.

1. Log in to Kaggle and open <https://www.kaggle.com/datasets/zygmunt/goodbooks-10k>.
2. Click **Download** and save the zip file.
3. Create a folder named `data` in the project root (next to `manage.py`).
4. Extract the zip into `data/`. You should then have:

```
LIBRA/
├── data/
│   ├── books.csv
│   ├── book_tags.csv
│   ├── tags.csv
│   └── ratings.csv      (used by train_taste_model)
└── manage.py
```

The app reads `books.csv`, `book_tags.csv`, `tags.csv` and `ratings.csv`. If the zip puts them in a subfolder, move them up into `data/` directly.

### 5. Build the database and the recommender

```bash
python manage.py migrate
python manage.py import_books        # loads the 10,000 books; safe to run again
python manage.py train_recommender   # takes a few seconds; prints a sanity check
python manage.py train_taste_model   # about 15 seconds; prints accuracy and example picks
python manage.py seed_demo           # optional: 20 demo members with loans and ratings
python manage.py createsuperuser     # your librarian login
python manage.py runserver
```

Open <http://127.0.0.1:8000/>, click **Log in**, and use the superuser you created. To try the member side, open any member's page, click **Give login** and enter an email, then log out and log in with that email. Until you set up email (next section), the code email is printed in the terminal running `runserver`: copy the code from there.

## Sending email

LIBRA sends one email: the code a new member enters to prove their address before choosing their password.

**Without any settings**, `EMAIL_HOST` is empty and emails are printed in the `runserver` terminal instead of being sent. That is enough for development.

**To send real email with Gmail:**

1. Use (or create) a Gmail account for the library. It is the address the emails come from.
2. Turn on 2-Step Verification for that account: <https://myaccount.google.com/security>.
3. Create an app password: <https://myaccount.google.com/apppasswords>. Name it "LIBRA". Google shows a 16-letter password once: copy it.
4. Add these lines to `.env`:

   ```
   EMAIL_HOST=smtp.gmail.com
   EMAIL_PORT=587
   EMAIL_USE_TLS=True
   EMAIL_HOST_USER=the-library-account@gmail.com
   EMAIL_HOST_PASSWORD=the16letterapppassword
   DEFAULT_FROM_EMAIL=LIBRA <the-library-account@gmail.com>
   ```

   Type the app password without spaces. Never use the account's normal password, and never commit `.env`.
5. Restart `runserver`. Give a member with your own email address a login, log out, and log in with that email to check that the code arrives.

Gmail allows about 500 emails a day, which is plenty for a library desk. Gmail always sends from `EMAIL_HOST_USER`, so keep `DEFAULT_FROM_EMAIL` on the same address.

**Other providers** (Outlook, Brevo, SendGrid, Mailgun, a school or company mail server) work the same way: put their SMTP host, port, username and password in the same settings. For a provider that uses port 465, set `EMAIL_PORT=465`, `EMAIL_USE_SSL=True` and `EMAIL_USE_TLS=False`.

If sending fails, the login page says "We couldn't send the email just now" and the error is printed in the `runserver` terminal. The most common causes are a wrong app password, spaces left in it, or 2-Step Verification not being on.

## Running the tests

```bash
python manage.py test
```

## How the recommender works

`train_recommender` builds one piece of text per book: its title, its authors and its 10 most-used tags from `book_tags.csv`. Each author name and tag is kept as one word (`jane_austen`, `science_fiction`). It turns these texts into TF-IDF vectors (scikit-learn's `TfidfVectorizer`, English stop words removed) and compares every pair of books by cosine similarity. For each book it saves the 10 most similar books to `ml_models/similar_books.joblib`.

- **Similar books** on a book page are that book's saved neighbours.
- **Member recommendations** combine the neighbours of the books the member rated 4–5 (or, if they have none, the books they borrowed). Closer matches count more. Books the member has already borrowed or rated are left out.

If `similar_books.joblib` is missing, the pages still work and show "Recommendations not trained yet." Run `train_recommender` again any time; the app picks up the new file automatically.

## How "Can't decide?" works

It follows the W8-10 lesson on putting a machine learning model into Django:

| Lesson step | In LIBRA |
|---|---|
| Train on a real dataset (`train.py`) | `python manage.py train_taste_model` (`apps/taste/management/commands/`) |
| Pick the features | `FEATURES` in `apps/taste/features.py`, used by both training and prediction, so the order always matches |
| Split, train, check accuracy | `train_test_split` (80/20), `RandomForestClassifier`, `accuracy_score` |
| Save with joblib | `ml_models/taste_model.pkl` |
| Load it in Django | `apps/taste/predictor.py`, loaded once and reloaded only when the file changes |
| Prediction model | `TastePrediction` (the answers) and `TastePick` (the books, best first) |
| Prediction form | `TasteForm` in `apps/taste/forms.py` |
| Receive input, predict, save, display | `apps/taste/views.py` |

**What the model learns.** Each training example is one reader and one book from `ratings.csv`. The label is whether the reader rated the book 4 or 5 stars. Each reader's ratings are split in half. The first half shows their taste: the genres of the books they liked, and whether those were mostly series, classics or bestsellers. Those are the same things the quiz asks. The second half are the books to predict, so the model never sees the answer in its inputs. Book features are the genres (groups of Goodreads tags), series or standalone, era, popularity and average rating.

**Length.** goodbooks-10k has no page counts, so the quiz asks about things the dataset does have: standalone or series, when it was written, and bestseller or hidden gem.

**From answers to picks.** The answers choose the shelf: books in the chosen genres that match the other answers. The model then ranks that shelf by how likely the reader is to rate each book 4–5 stars. With several genres chosen, the genres take turns so one can't crowd out the others. If fewer than 25 books match every answer, answers are relaxed one at a time, in this order: popularity, era, series, then genre. The results page says which answers were relaxed. Books the member has borrowed or rated are left out. So are later books in a series (start at #1), box sets and omnibus editions, books not in English, and comics unless the reader chose them.

**Accuracy.** Training prints the model's accuracy next to the score from always guessing "liked" (about 0.68 against 0.66). Most readers like most of the books they choose to read, so the main thing the model learns is which books readers tend to love. The quiz answers then point it at the right shelf.

Books a librarian adds by hand have no dataset features, so they aren't suggested. If `taste_model.pkl` is missing, the quiz page says the suggestion model isn't ready yet.

### Notes on the dataset

- In `books.csv`, the column `book_id` is the Goodreads ID; it matches `goodreads_book_id` in `book_tags.csv`. LIBRA stores it as `Book.goodreads_book_id`. (The `id` column is a separate 1–10000 numbering used only by `ratings.csv`.)
- Many tags are reading-list labels rather than topics (`to-read`, `favorites`, `owned`, `kindle`, `read-in-2015`, …). These are skipped when picking a book's top tags.
- ISBNs lost their leading zeros in the CSV; the import pads them back to 10 digits.
- Some books have no year, and a few have negative years (works from before 1 AD).

## Project layout

```
config/          settings (reads .env), main URLs
apps/
  core/          dashboard, seed_demo command, Bootstrap form helper,
                 librarian_required / member_required (decorators.py)
  books/         Book model and pages, import_books, train_recommender,
                 dataset.py (CSV reading), recommender.py
  members/       Member model and pages; login_codes.py (the emailed code
                 a new member sets up their login with), its email in
                 templates/members/emails/, and the setup pages
  loans/         Loan and Rating models, borrow/return, overdue list, ratings
  portal/        the member portal at /my/: dashboard, catalogue, book pages
  taste/         "Can't decide?": features.py, train_taste_model, predictor.py,
                 the quiz form, TastePrediction/TastePick history
templates/       app layout (sidebar + top bar), login and password pages, 403 page,
                 shared form/pagination/delete pages
static/css/      libra.css: the LIBRA theme on top of Bootstrap 5
static/images/   logos (originals plus light/dark and name-only variants)
data/            goodbooks-10k CSVs (not in git)
ml_models/       trained recommender and taste model (not in git)
```

## Design

- **Palette:** brown `#5c3a26`, sage `#a3b18a`, cream `#f1e7d3`, plus darker and lighter shades of each for hover states and readable text. All colours live as CSS variables at the top of `static/css/libra.css`.
- **Fonts:** Cormorant Garamond for headings (it matches the logo lettering) and DM Sans for text, from Google Fonts. Icons are Bootstrap Icons.
- **Logos:** `LIBRALogowithtext.svg` and `LIBRA_Logo.svg` are the originals. The `libra-*-light.svg` variants are for brown backgrounds and the `libra-*-dark.svg` variants for cream ones. The `libra-name-*` versions drop the tagline so they stay legible at small sizes.
- **Covers:** books without a cover in the dataset get a brown placeholder cover with a sage bookmark, borrowed from the logo.

The Django admin is at <http://127.0.0.1:8000/admin/> for staff users.
