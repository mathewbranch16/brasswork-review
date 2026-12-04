"""Read applications.jsonl line by line and sort lines into valid records and rejections.

Input:  path to applications.jsonl
Output: (records, rejections): records are dicts with their line number; rejections are rows for rejected.csv
"""
