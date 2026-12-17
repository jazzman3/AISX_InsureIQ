"""Synthetic-only actuarial and decision support benchmark. No individual eligibility decisions."""
import numpy as np
from sklearn.linear_model import LogisticRegression, PoissonRegressor, GammaRegressor
from sklearn.ensemble import RandomForestClassifier, IsolationForest
from sklearn.calibration import CalibratedClassifierCV, calibration_curve
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss, log_loss, mean_poisson_deviance, mean_gamma_deviance
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

FEATURES=['document_count','duplicate_count','amount_discrepancy','missing_fields']
def dataset(seed=42,n=2400):
    r=np.random.default_rng(seed); x=np.column_stack([r.poisson(5,n),r.poisson(.5,n),r.beta(1,5,n),r.poisson(1,n)]).astype(float)
    p=1/(1+np.exp(-(-3+.65*x[:,1]+4*x[:,2]+.35*x[:,3])))
    y=r.binomial(1,p); exposure=r.uniform(.25,2,n); z=np.column_stack([r.uniform(0,1,n),r.integers(0,4,n)])
    freq=r.poisson(exposure*np.exp(-1+.6*z[:,0]+.15*z[:,1])); sev=r.gamma(3,np.exp(7+.4*z[:,0]+.1*z[:,1])/3)
    return x,y,z,exposure,freq,sev

def train(seed=42):
    x,y,z,e,f,s=dataset(seed); a,b=1440,1920
    # Chronological synthetic partitions: training, calibration, held-out test.
    base=make_pipeline(StandardScaler(),LogisticRegression(max_iter=500)); base.fit(x[:a],y[:a]);
    # Independently fitted calibration on held-out calibration partition.
    raw=base.decision_function(x[a:b]).reshape(-1,1); cal=LogisticRegression().fit(raw,y[a:b])
    p=cal.predict_proba(base.decision_function(x[b:]).reshape(-1,1))[:,1]; q=base.predict_proba(x[b:])[:,1]
    rf=RandomForestClassifier(n_estimators=60,max_depth=5,random_state=seed,n_jobs=1).fit(x[:a],y[:a]); rf_p=rf.predict_proba(x[b:])[:,1]
    iso=IsolationForest(n_estimators=40,random_state=seed).fit(x[:a]);
    poisson=PoissonRegressor(alpha=.01).fit(z[:a],f[:a]/e[:a],sample_weight=e[:a]); gamma=GammaRegressor(alpha=.01).fit(z[:a],s[:a]);
    obs,pred=calibration_curve(y[b:],p,n_bins=8,strategy='quantile')
    groups={}
    for k,mask in [('low_document_count',x[b:,0]<5),('higher_document_count',x[b:,0]>=5)]:
        groups[k]={'n':int(mask.sum()),'brier':float(brier_score_loss(y[b:][mask],p[mask]))}
    metrics={'synthetic':True,'records':len(x),'train':a,'calibration_records':b-a,'test':len(x)-b,'auc':float(roc_auc_score(y[b:],p)),'pr_auc':float(average_precision_score(y[b:],p)),'brier':float(brier_score_loss(y[b:],p)),'uncalibrated_brier':float(brier_score_loss(y[b:],q)),'log_loss':float(log_loss(y[b:],p)),'baseline_auc':.5,'random_forest_auc':float(roc_auc_score(y[b:],rf_p)),'poisson_deviance':float(mean_poisson_deviance(f[b:]/e[b:],poisson.predict(z[b:]),sample_weight=e[b:])),'gamma_deviance':float(mean_gamma_deviance(s[b:],gamma.predict(z[b:]))),'calibration':[{'predicted':float(v),'observed':float(o)} for o,v in zip(obs,pred)],'diagnostic_slices':groups,'mean_expected_frequency':float(poisson.predict(z[b:]).mean()),'mean_expected_severity':float(gamma.predict(z[b:]).mean())}
    # Gate is educational, not actuarial approval.
    metrics['gate_pass']=metrics['auc']>=.60 and metrics['brier']<float(brier_score_loss(y[b:],np.full(len(p),y[:a].mean())))
    metrics['seed']=seed
    metrics['gate_note']='Fixed synthetic release acceptance test; do not tune against this test set.'
    return {'base':base,'cal':cal,'poisson':poisson,'gamma':gamma,'isolation':iso},metrics
