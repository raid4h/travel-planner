# AI-Assisted Travel Planner

A web app for planning trips: create a trip, search destinations on a map, see the weather forecast, find hotels within your budget, and let AI build a day-by-day itinerary. Built for our CSE327 Software Engineering course.

## Features

- **Accounts and trips :** register, log in, create and manage trips (destination, dates, travelers, budget, currency), trip form filling and budget proposals using Gemini by typing or with voice.

- **Destinations and map:** search any place, save it to your account or to a trip, and see it on an interactive map.
- **Weather:** 7-day forecast for each saved destination, cached for 3 hours.
- **Hotel recommendations:** nearby hotels within the trip's budget, with prices shown in the trip's currency.
  - Sort by distance, price or rating, and filter by stars.
  - Hotel markers on the map, linked to the list.
  - Save hotels, and open each hotel's website or its Google Maps page.
  - **Itinerary on the map:** each activity appears as a numbered marker, with one color per day and a dashed line joining the day's stops.

- **AI itinerary:** Gemini generates a day-by-day itinerary for a trip. You can edit and reorder activities and export a PDF.

- **Budget and dashboard:** track expenses and see a summary of the trip, or ask Gemini to propose a budget.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | Django Templates, HTML, JavaScript, Tailwind CSS |
| Backend | Django, Django REST Framework |
| Database | PostgreSQL |
| AI | Google Gemini API |
| Map | Leaflet with OpenStreetMap tiles |
| Place search | Nominatim (OpenStreetMap) |
| Weather | Open-Meteo |
| Hotels | OpenStreetMap data through the Overpass API |
| Exchange rates | open.er-api.com |
| Deployment | Vercel |

All outside services are called from the Django backend, so no secret key is ever sent to the browser. The only direct browser calls are the map tile images.

## Project structure

```
config/          Django settings and the main URL list
accounts/        Register, login, profile
trips/           Trip management
destinations/    Destinations, map, weather, hotels, saved hotels
  services/      geocoding.py, weather.py, hotels.py, currency.py, itinerary_stops.py
itinerary/       AI itinerary and PDF export
budget/          Budget and expenses
dashboard/       Dashboard
templates/       HTML templates (one folder per app, plus base.html and partials)
static/js/       JavaScript (map.js, destinations.js, hotels.js, weather.js, ...)
```

## Getting started

You need Python 3.13, Node.js, and PostgreSQL installed.

1. Clone the repository and open the folder.
2. Create and activate a virtual environment:
   ```
   python -m venv venv
   venv\Scripts\activate
   ```
3. Install the Python packages:
   ```
   pip install -r requirements.txt
   ```
4. Create a PostgreSQL database named `travel_planner` (for example in pgAdmin).
5. Create a `.env` file in the project root (see below).
6. Set up the database tables:
   ```
   python manage.py migrate
   ```
7. Install and build the CSS:
   ```
   npm install
   npm run build
   ```
   If the build script has another name, check `scripts` in `package.json`.
8. Start the app:
   ```
   python manage.py runserver
   ```
   Open http://127.0.0.1:8000/

After every `git pull` or merge from `main`, run `pip install -r requirements.txt` and `python manage.py migrate` again, then restart the server.

## Environment variables

Create `.env` in the project root. Never commit this file.

```
SECRET_KEY=change-me
DEBUG=True
DB_NAME=travel_planner
DB_USER=postgres
DB_PASSWORD=your-database-password
DB_HOST=localhost
DB_PORT=5432
GEMINI_API_KEY=your-gemini-key
GEMINI_API_KEYS=your-gemini-key
```

Get a free Gemini key at https://aistudio.google.com/apikey. Free-tier limits apply per Google project, so avoid clicking "Generate" repeatedly.

## Main API endpoints

| Endpoint | Purpose |
|---|---|
| `GET /api/destinations/search/?q=` | Search places |
| `GET/POST /api/destinations/` | List and save destinations |
| `GET /api/destinations/<id>/weather/` | 7-day forecast |
| `GET /api/destinations/hotels/?lat=&lon=&trip=` | Hotels near a point, filtered by the trip's budget |
| `GET /api/destinations/itinerary-stops/?trip=` | Itinerary stops for the map |
| `GET/POST/DELETE /api/saved-hotels/` | Saved hotels |
| `GET /api/itineraries/` | AI itineraries |
| `POST /api/itineraries/generate/` | Generate an AI itinerary |

## Good to know

- **Hotel prices are estimates.** OpenStreetMap has no live prices, so each price is estimated from the star rating and labelled "est." in the app. The hotel budget is 40% of the trip budget, divided by the nights and rooms.
- **Hotel data for the demo.** The free Overpass service is sometimes slow or busy. Real search results for the demo destinations are saved as files in `destinations/hotel_seed/` so they load instantly on every machine.
- **Place search limit.** Nominatim allows about one request per second.
- **Map tiles** come from OpenStreetMap and show place names in each country's own language.

## Team

| Member | Responsibility |
|---|---|
| Nafisa | Accounts, trip management |
| Raidah | Destinations, map, weather, hotels |
| Mariam | Itinerary |
| Alimul | Budget, dashboard |

## Git workflow

- `main` is protected: changes go in through pull requests.
- Work on branches named `feature/<name>-<topic>`.
- Shared files (`config/settings.py`, `config/urls.py`, `templates/base.html`, `requirements.txt`)

## Data credits

Map and hotel data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). Weather by [Open-Meteo](https://open-meteo.com/). Exchange rates by [Exchange Rate API](https://www.exchangerate-api.com).