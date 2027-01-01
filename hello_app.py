import streamlit as st

st.title("⚽ Premier League Transfer Value Predictor")
st.write("Coming soon: my model's predictions.")

goals = st.slider("Goals", 0, 40, 10)
assists = st.slider("Assists", 0, 20, 5)

st.metric("Goal contributions", goals + assists)