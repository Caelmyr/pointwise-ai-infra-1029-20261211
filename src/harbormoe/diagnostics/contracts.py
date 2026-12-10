from random import Random

from ..tokens.contracts import Segment, Token
from ..tokens.service import packed


def field_request(k=1,ready=True):
    segment = Segment('quay-speech',1,3,(
        Token(0,(2.0,),(('generic',1.0),('harbor-specialist',3.0))),
        Token(2,(3.0,),(('generic',3.0),('harbor-specialist',1.0))),
    ),2)
    return {'client':'quay','job':'shift-call','input':packed(segment,1,4),'rule':{'top_k':k},
            'experts':{'harbor-specialist':{'row':[10],'online':ready},'generic':{'row':[2]}}}


def synthetic(size,seed):
    generator = Random(seed)
    expert_names = ('generic','mezzanine','pier','warehouse')
    features = []
    for pos in range(size):
        if pos%11==5:
            continue
        vector = tuple(generator.randint(-20,20)/4 for _ in range(4))
        logits = tuple((name,generator.randint(-20,20)/3) for name in expert_names)
        features.append(Token(pos,vector,logits))
    segment = Segment('test-cell',4,size,tuple(features),len(features))
    catalog = {name:{'row':[float(i+1),1.,0.0,-2.], 'bias':float(i)} for i,name in enumerate(expert_names)}
    return segment,catalog
