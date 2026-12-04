# basketball-shot-tracker

- `frontend/`: Expo / React Native app. Run with `cd frontend && npx expo start`.
  On phones it's the shot tracker. In a browser (`npm run web`) it's the parents and coaches website
  in `frontend/src/website/`: log in, see players' stats and heat maps, add youth players, invite parents,
  and make login links. It calls the API at `EXPO_PUBLIC_API_URL` (default `http://localhost:8000`).
- `backend/`: Django API that stores the data. See [backend/README.md](backend/README.md).
