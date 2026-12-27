"""Small reproducible experiments for independent observations."""
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression,Ridge
from sklearn.metrics import balanced_accuracy_score, f1_score, mean_absolute_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from backend.app.services.analysis import numeric, require

def train(source, target, features, task):
    require(target in source and features and target not in features and set(features)<=set(source.columns),
            'Choose a target and at least one different predictor.')
    require(len(features)<=25 and len(set(features))==len(features), 'Choose up to 25 distinct features.')
    df = source.drop_duplicates().dropna(subset=[target])
    require(len(df)>=40, 'Use at least 40 distinct rows with known targets.')
    if len(df)>10000:
        df=df.sample(10000, random_state=42)
    y = df[target]
    classification = task=='classification'
    if classification:
        require(2<=y.nunique()<=20 and y.value_counts().min()>=5,
                'Classification requires 2–20 classes, each with at least five examples.')
        models = [('Majority baseline',DummyClassifier(strategy='most_frequent')),
                  ('Logistic regression',LogisticRegression(max_iter=1000,class_weight='balanced')),
                  ('Random forest',RandomForestClassifier(n_estimators=80,min_samples_leaf=4,
                                                         class_weight='balanced',random_state=42))]
    else:
        require(task=='regression' and numeric(y) and y.nunique()>1,'Pick a varying numeric target for regression.')
        y = pd.to_numeric(y).astype(float)
        models = [('Median baseline',DummyRegressor(strategy='median')),
                  ('Ridge regression',Ridge(solver='lsqr')),
                  ('Random forest',RandomForestRegressor(n_estimators=80,min_samples_leaf=4,random_state=42))]
    a,b,ya,yb = train_test_split(df[features],y,test_size=.2,random_state=42,
                                 stratify=y if classification else None)
    nums = [c for c in features if numeric(a[c])]
    cats = [c for c in features if c not in nums]
    for c in cats:
        require(0<a[c].nunique()<=100, f'Remove {c} from predictors. Text features need 1–100 training categories.')
    for x in (a,b):
        for c in nums:
            x[c]=pd.to_numeric(x[c],errors='coerce').astype(float)
    pre = ColumnTransformer([
        ('numeric',make_pipeline(SimpleImputer(strategy='median'),StandardScaler()),nums),
        ('text',make_pipeline(SimpleImputer(strategy='most_frequent'),OneHotEncoder(handle_unknown='ignore')),cats)
    ])
    train_x = pre.fit_transform(a)
    test_x = pre.transform(b)
    scores = []
    for name, estimator in models:
        pred = estimator.fit(train_x,ya).predict(test_x)
        if classification:
            primary=balanced_accuracy_score(yb,pred)
            secondary=f1_score(yb,pred,average='macro',zero_division=0)
        else:
            primary=mean_absolute_error(yb,pred)
            secondary=r2_score(yb,pred)
        scores.append([name,float(primary),float(secondary)])
    scores.sort(key=lambda row:row[1],reverse=classification)
    return dict(scores=scores,train=len(a),test=len(b),target=target,task=task,features=features)
