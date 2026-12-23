"""Create an explicitly unfinished human review form; never generate judgments."""
import argparse
import json
from pathlib import Path

def template(inventory):
    return {'schema_version':1,'source':'human_attested','reviewer_id':None,
        'rubric_version':inventory['rubric_version'],'labels_sha256':inventory['labels_sha256'],
        'labels_accepted':False,'relevance_accepted':False,
        'reviews':[{'claim_id':row['claim_id'],'rating':None} for row in inventory['claims'] if row['repetition']==1]}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('inventory',type=Path);parser.add_argument('output',type=Path)
    args=parser.parse_args()
    with args.output.open('x',encoding='utf-8') as stream:json.dump(template(json.loads(args.inventory.read_bytes())),stream,indent=2)
