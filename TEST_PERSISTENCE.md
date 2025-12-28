# Testing Session Persistence Fix

## What Was Changed
1. **Store Persistence Config** (`frontend/src/store/councilStore.ts`):
   - Added `user` and `view` to the `partialize` function so they are saved to localStorage
   - Updated `merge` function to restore persisted `user` and `view` on page reload
   - When a user is restored, the view defaults to `"chat"` instead of `"landing"`

2. **Chat UI** (`frontend/src/components/ChatPanel.tsx`):
   - Added a "← Back" button in the chat header that returns to the landing page

3. **Test** (`frontend/tests/e2e/auth.spec.ts`):
   - Added `session persists across reload and back button returns to landing` test

## How to Test Manually

### Step 1: Start the Dev Server
```bash
cd /Users/tanvir/Desktop/Pakna_council/frontend
npm run dev
```
The app will be running on `http://localhost:5173`

### Step 2: Sign In
1. Open the app in your browser
2. Click "Start Session" button
3. Enter username: `testuser`
4. Enter password: `anypassword`
5. Click "Sign In"
6. You should see the chat page with "Send a message to start the council"

### Step 3: Reload the Page
1. Press `F5` or `Cmd+R` to reload
2. **Expected Result**: You should still be on the chat page (NOT returned to landing)
3. You should still be logged in (user is persisted)

### Step 4: Test the Back Button
1. On the chat page, look for the "← Back" button in the top-left of the header
2. Click the back button
3. **Expected Result**: You should return to the landing page

### Step 5: Reload Again
1. Back on the landing page, press `F5` to reload
2. **Expected Result**: You should be on the landing page (not logged in)
3. This is correct behavior — you explicitly logged out by clicking Back

## Verify in DevTools

### Check localStorage:
1. Open DevTools (F12)
2. Go to Application > Local Storage > http://localhost:5173
3. Look for key: `pakna-council-store`
4. The value should contain:
   ```json
   {
     "state": {
       "user": { "id": "...", "username": "testuser" },
       "view": "chat",
       "rag": { ... },
       ...
     },
     "version": 0
   }
   ```

### Check Console:
- No errors should appear
- The app should load without timeouts

## Commits

All changes have been merged into `main`:
- Commit: `568dfb8` - fix(auth): remove debug log and finalize persistence fix
- Commit: `17db530` - chore: merge feat/three-optimizations into main (include auth persistence/back button/test)

## Troubleshooting

**Issue: Still returning to landing after reload**
- Clear browser cache: `Ctrl+Shift+Delete` or `Cmd+Shift+Delete`
- Clear localStorage in DevTools Console: `localStorage.clear()`
- Reload the page

**Issue: Back button not visible**
- Make sure you're on the chat page (should see "Pakna Council" header with status)
- The "← Back" button is in the top-left corner of the header

**Issue: Can't see store in localStorage**
- The store uses Zustand's persist middleware
- It saves to localStorage automatically
- Key name is `pakna-council-store` (check for this exact key)
