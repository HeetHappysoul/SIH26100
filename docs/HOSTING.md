# Public demo

Live at https://sih26100-hjclqmbsdcxkhnr3kgypz5.streamlit.app/

The demo runs on Streamlit Community Cloud, which starts [streamlit_app.py](../streamlit_app.py) from this repo. It needs no key and no secrets.

That file switches on demo mode in code, so a wrong setting on the host can't undo it:

- Uploads are hidden, and Gemini is never called. Visitors see results saved from real runs.
- There is no name field. Typed decisions are erased when the host restarts the app.
- Each visitor sees only their own decisions.

## Deploy

1. Sign in at [share.streamlit.io](https://share.streamlit.io) with the GitHub account that owns the repo. Public repo access is enough.
2. Select **Create app**, then choose to deploy from GitHub.
3. Repository `HeetHappysoul/SIH26100`, branch `main`, main file `streamlit_app.py`.
4. In **Advanced settings**, choose Python **3.13** or newer. The host's default is older, and BidLens won't install on it. Leave **Secrets** empty.
5. Deploy.

The app sleeps after 12 hours without visitors. The next visitor has to select a button to wake it, so open the link yourself before an interview. A push to `main` updates the app.

To try the same file on your own computer: `uv run python -m streamlit run streamlit_app.py`
