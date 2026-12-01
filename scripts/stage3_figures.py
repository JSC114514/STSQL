"""Vector figures at final LNCS text width. Run with a Python that includes matplotlib."""
import json
from pathlib import Path
import re
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.text import Text

WIDTH=12.2/2.54
TASKS=("goal","spatial","object","10")
LABELS=("Goal","Spatial","Object","LIBERO-10")
STYLES=(("-","o"),("--","s"),("-.","^"),(":","D"))
GRAY=("#151515","#555555","#404040","#767676")

plt.rcParams.update({"font.family":"DejaVu Sans","font.size":7,"axes.labelsize":7.5,"axes.titlesize":8,
                     "legend.fontsize":7,"xtick.labelsize":7,"ytick.labelsize":7,
                     "pdf.fonttype":42,"svg.fonttype":"none","axes.spines.top":False,"axes.spines.right":False,
                     "axes.linewidth":.65,"xtick.major.size":2,"ytick.major.size":2})


def panels():
    fig,axs=plt.subplots(1,2,figsize=(WIDTH,2.50))
    fig.subplots_adjust(left=.112,right=.98,top=.87,bottom=.34,wspace=.44)
    for ax in axs:
        ax.grid(axis="y",color=".86",linewidth=.5)
        ax.set_axisbelow(True)
    return fig,axs


def save(fig,folder,name):
    from matplotlib.ticker import FixedLocator, NullLocator
    for ax in fig.axes:
        for axis,limits in ((ax.xaxis,ax.get_xlim()),(ax.yaxis,ax.get_ylim())):
            lo,hi=sorted(limits)
            ticks=[v for v in axis.get_majorticklocs() if lo<=v<=hi]
            axis.set_major_locator(FixedLocator(ticks))
            axis.set_minor_locator(NullLocator())
    fig.canvas.draw()
    renderer=fig.canvas.get_renderer()
    text=[t for t in fig.findobj(Text) if t.get_visible() and t.get_text()]
    assert all(t.get_fontsize()>=7 for t in text)
    box=fig.bbox
    for text_item in text:
        extent=text_item.get_window_extent(renderer)
        if extent.width and extent.height:
            assert box.x0-1<=extent.x0 and extent.x1<=box.x1+1 and box.y0-1<=extent.y0 and extent.y1<=box.y1+1,(name,text_item.get_text(),extent.bounds)
    for ax in fig.axes:
        for labels in (ax.get_xticklabels(),ax.get_yticklabels()):
            rects=[x.get_window_extent(renderer) for x in labels if x.get_visible() and x.get_text()]
            assert all(not a.overlaps(b) for i,a in enumerate(rects) for b in rects[i+1:]),name
    for ext in ("pdf","svg","png"):
        fig.savefig(folder/f"{name}.{ext}",dpi=300,facecolor="white")
    pdf=(folder/(name+".pdf")).read_bytes()
    bounds=re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)",pdf)
    assert bounds and abs(float(bounds[1])/72*2.54-12.2)<.001
    report=dict(width_cm=12.2,min_font_pt=min(t.get_fontsize() for t in text),preview_dpi=300,
                vector_pdf=True,svg_text=True,ticks_checked=True)
    plt.close(fig)
    return report


def scalability(d,folder):
    fig,(a,b)=panels()
    rows=[r for r in d["hot"] if r["size"]==10000 and r["threads"]==1 and r["case"]=="matrix"]
    configs=[("point","full_scan"),("point","summary_pruned"),("segment","full_scan"),("segment","summary_pruned")]
    handles=[]
    for i,(mode,path) in enumerate(configs):
        series=sorted((r for r in rows if r["k"]==1 and (r["mode"],r["strategy"])==(mode,path)),key=lambda r:r["target_pct"])
        y=[r["strategy_sql_ms_p50"] for r in series]
        high=[r["strategy_sql_ms_p95"]-m for m,r in zip(y,series)]
        ls,marker=STYLES[i]
        desc=mode.capitalize()+" / "+("full" if path=="full_scan" else "pruned")
        color=GRAY[i]
        a.errorbar([x+(i-1.5)*.05 for x in range(len(y))],y,yerr=[[0]*len(y),high],linestyle=ls,marker=marker,
                   color=color,linewidth=.9,markersize=3,capsize=1.6,elinewidth=.65)
        handles.append(Line2D([],[],color=color,linestyle=ls,marker=marker,markersize=3,label=desc))
    a.set_xticks(range(5),["0","1","5","20","50"]);a.set_xlabel("Target hit rate (%)")
    a.set_ylabel("Strategy SQL (ms)");a.set_yscale("log")
    from matplotlib.ticker import LogLocator, NullFormatter
    a.yaxis.set_major_locator(LogLocator(base=10,numticks=5));a.yaxis.set_minor_formatter(NullFormatter())
    a.set_title("(a) Selectivity · one box",loc="left")
    prof={p["id"]:p for p in d["profiles"] if p["strategy"]=="summary_pruned"}
    ticks=[]
    for j,k in enumerate((1,3,5)):
        for i,path in enumerate(("full_scan","summary_pruned")):
            r=next(r for r in rows if (r["k"],r["target_pct"],r["mode"],r["strategy"])==(k,20,"point",path))
            y=r["strategy_sql_ms_p50"];high=r["strategy_sql_ms_p95"]-y
            b.bar(j+(i-.5)*.35,y,.32,facecolor="white" if i else ".36",edgecolor=".15",linewidth=.6,
                  hatch="///" if i else None)
            b.errorbar(j+(i-.5)*.35,y,yerr=[[0],[high]],fmt="none",ecolor=".12",capsize=2,linewidth=.7)
        ticks.append(f"{k}\n{100*r['fast_rate']:.0f}%")
        assert r["id"] in prof
    b.set_xticks(range(3),ticks);b.set_xlabel("Boxes / pruned episodes");b.set_ylabel("Strategy SQL (ms)")
    b.set_title("(b) Point · 20% target",loc="left")
    fig.legend(handles=handles,loc="lower left",bbox_to_anchor=(.025,.005),ncol=2,frameon=False,
               handlelength=2.0,columnspacing=.9,handletextpad=.45)
    fig.legend(handles=[Patch(facecolor=".36",edgecolor=".15",label="Full"),Patch(facecolor="white",edgecolor=".15",hatch="///",label="Pruned")],
               loc="lower right",bbox_to_anchor=(.97,.005),frameon=False,handlelength=1.4)
    return save(fig,folder,"fig1_scalability_latency")


def tradeoff(d,folder):
    fig,(a,b)=panels()
    pct=("P50","P75","P90","P95","P99","None")
    shown=("P50","P90","None")
    lines=[]
    for i,task in enumerate(TASKS):
        rows={r["quantile"]:r for r in d["sweep"] if r["suite"]==task and r["factor"]==1}
        ls,m=STYLES[i]
        line,=a.plot(range(6),[100*rows[p]["retention"] for p in pct],linestyle=ls,marker=m,color=GRAY[i],
                     linewidth=1,markersize=3,label=LABELS[i])
        lines.append(line)
        b.bar([j+(i-1.5)*.2 for j in range(3)],[100*rows[p]["reduction"] for p in shown],.19,
              facecolor=(".85",".66","white",".42")[i],edgecolor=".18",hatch=("","///","xxx","..")[i],linewidth=.55,
              label=LABELS[i])
    a.set_xticks(range(6),["50","75","90","95","99","Off"]);a.set_ylabel("Retained episodes (%)")
    b.set_xticks(range(3),["50","90","Off"]);b.set_ylabel("Review frame reduction (%)")
    for ax in (a,b):
        ax.set_ylim(0,105);ax.set_yticks([0,25,50,75,100]);ax.set_xlabel("Displacement percentile")
    a.set_title("(a) Rule retention",loc="left");b.set_title("(b) Frames spared",loc="left")
    fig.legend(handles=lines,loc="lower left",ncol=2,bbox_to_anchor=(.015,.002),frameon=False,columnspacing=.7,handlelength=1.7)
    fig.legend(*b.get_legend_handles_labels(),loc="lower right",ncol=2,bbox_to_anchor=(.99,.002),frameon=False,
               columnspacing=.7,handlelength=1.2)
    return save(fig,folder,"fig2_curation_tradeoff")


if __name__=="__main__":
    out=Path(sys.argv[1])
    d=json.loads((out/"stage3_results.json").read_text(encoding="utf-8"))
    folder=out/"figures";folder.mkdir(exist_ok=True)
    if "--fig1-only" in sys.argv:
        metadata=folder/"figure_checks.json"
        facts=json.loads(metadata.read_text(encoding="utf-8")) if metadata.is_file() else {}
        facts["fig1"]=scalability(d,folder)
    else:
        facts={name:func(d,folder) for name,func in (("fig1",scalability),("fig2",tradeoff))}
    (folder/"figure_checks.json").write_text(json.dumps(facts,indent=2)+"\n", encoding="utf-8")
