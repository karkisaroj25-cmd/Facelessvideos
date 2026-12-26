Nepali news video bot
10 stories from Ujyaalo Online, photo + voice, a number card (1-10) after each. Publishes at 10 AM, 3 PM and 6 PM Nepal time to the repo's Releases.
Setup
Create a GitHub repo and upload these files (keep the .github/workflows folder).
Settings > Actions > General > Workflow permissions: "Read and write".
Actions tab > News video > Run workflow, to test.
Run on your computer
pip install -r requirements.txt
python make_video.py --demo   # fake news, test the design
python make_video.py          # real news
Needs ffmpeg and a Devanagari font.
Get Ujyaalo Online's permission before republishing its photos and text.
