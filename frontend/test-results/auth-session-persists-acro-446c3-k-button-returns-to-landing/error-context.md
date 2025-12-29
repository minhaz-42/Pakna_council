# Page snapshot

```yaml
- main [ref=e5]:
  - generic [ref=e6]:
    - button "Back to Home" [ref=e31] [cursor=pointer]:
      - generic [ref=e32]:
        - img [ref=e33]
        - generic [ref=e35]: Back to Home
    - generic [ref=e39]:
      - generic [ref=e41]:
        - img [ref=e45]
        - heading "Welcome Back" [level=1] [ref=e47]
        - paragraph [ref=e48]: Enter your credentials to access the council
      - generic [ref=e49]:
        - generic [ref=e51]:
          - generic [ref=e52]: Username
          - textbox "Username" [ref=e53]: persistuser
          - generic [ref=e54]: Choose a display name (kept locally).
        - generic [ref=e56]:
          - generic [ref=e57]: Password
          - textbox "Password" [ref=e58]: GoodP@ss1
          - generic [ref=e59]:
            - button "Show password" [ref=e60] [cursor=pointer]:
              - img [ref=e61]
            - button "Forgot password" [ref=e63] [cursor=pointer]: Forgot?
        - generic [ref=e65]:
          - img [ref=e66]
          - generic [ref=e68]: invalid credentials
        - button "Sign in" [ref=e69] [cursor=pointer]:
          - generic [ref=e70]:
            - text: Sign in
            - img [ref=e71]
        - generic [ref=e78]: New to council?
        - button "Create New Council" [ref=e79] [cursor=pointer]:
          - generic [ref=e80]:
            - text: Create New Council
            - img [ref=e81]
      - paragraph [ref=e84]: Your data remains on your machine • Secured with local encryption
```