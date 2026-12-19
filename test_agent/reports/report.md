# AI Test Agent – Report

- Target: `http://127.0.0.1:8765/index.html`
- Model: `qwen2.5:7b` (local, via Ollama)
- Run at: 2026-12-20 00:04
- Result: **4/5 passed**

## 1. PASS – Enter username admin and a wrong password, click login, and check that an error message is shown.

Browser actions the agent took:

1. `fill #username = 'admin'`
1. `fill #password = 'wrongpass1'`
1. `click #login-btn`

- Expected: An error message is visible
- Verdict: "Invalid username or password" appeared on the page.
- Time: 6.8s

![screenshot](test_1.png)

## 2. PASS – Log in with username admin and password admin123 and check that the welcome message appears.

Browser actions the agent took:

1. `fill #username = 'admin'`
1. `fill #password = 'admin123'`
1. `click #login-btn`

- Expected: The welcome message is visible
- Verdict: The welcome message 'Welcome back, admin!' appeared on the page.
- Time: 6.8s

![screenshot](test_2.png)

## 3. PASS – Click the login button without filling anything and check that it says username is required.

Browser actions the agent took:

1. `click #login-btn`

- Expected: A message saying 'Username is required' is visible
- Verdict: 'Username is required' is visible on the page.
- Time: 3.6s

![screenshot](test_3.png)

## 4. PASS – Log in as admin with password admin123, then log out and check that the login form is shown again.

Browser actions the agent took:

1. `fill #username = 'admin'`
1. `fill #password = 'admin123'`
1. `click #login-btn`
1. `click #logout-btn`

- Expected: The login form is displayed with empty fields and a login button
- Verdict: The login form is displayed with empty fields and a login button as expected.
- Time: 7.5s

![screenshot](test_4.png)

## 5. FAIL – Check that a "Forgot password" link is present on the login page.

Browser actions the agent took:

- (none, page check only)

- Expected: A link with the text Forgot password is visible
- Verdict: The 'Forgot password' link is missing from the visible links.
- Time: 2.0s

![screenshot](test_5.png)
