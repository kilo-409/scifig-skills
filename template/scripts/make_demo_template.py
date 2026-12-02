#!/usr/bin/env python3
"""Write a small but real .pptx template (4:3, dark-green theme, Times/SimHei).

Used as the "unit template" in tests: it has its own slide size, its own theme
fonts and colours, its own master band and three layouts with placeholders at
their own coordinates.  A deck that "applies" it must inherit all of that, so the
checks can compare the output against this file part by part.
"""
from __future__ import annotations

import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scifig_pptx as P   # noqa: E402

CM = lambda v: int(round(float(v) * 360000))  # noqa: E731
W, H = CM(25.4), CM(19.05)          # 4:3

THEME = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Unit Academic 4x3">
 <a:themeElements>
  <a:clrScheme name="Unit">
   <a:dk1><a:srgbClr val="1A1A1A"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>
   <a:dk2><a:srgbClr val="12321F"/></a:dk2><a:lt2><a:srgbClr val="F2F5F1"/></a:lt2>
   <a:accent1><a:srgbClr val="1F5C3A"/></a:accent1>
   <a:accent2><a:srgbClr val="B8860B"/></a:accent2>
   <a:accent3><a:srgbClr val="4C6E91"/></a:accent3>
   <a:accent4><a:srgbClr val="8C2F39"/></a:accent4>
   <a:accent5><a:srgbClr val="5B6E3C"/></a:accent5>
   <a:accent6><a:srgbClr val="6A4C93"/></a:accent6>
   <a:hlink><a:srgbClr val="0563C1"/></a:hlink><a:folHlink><a:srgbClr val="954F72"/></a:folHlink>
  </a:clrScheme>
  <a:fontScheme name="Unit">
   <a:majorFont><a:latin typeface="Times New Roman"/><a:ea typeface="SimHei"/><a:cs typeface=""/></a:majorFont>
   <a:minorFont><a:latin typeface="Times New Roman"/><a:ea typeface="SimSun"/><a:cs typeface=""/></a:minorFont>
  </a:fontScheme>
  <a:fmtScheme name="Unit">
   <a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
    <a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
    <a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>
   <a:lnStyleLst><a:ln w="6350"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>
    <a:ln w="12700"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>
    <a:ln w="19050"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>
   <a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle>
    <a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>
   <a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
    <a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
    <a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst>
  </a:fmtScheme>
 </a:themeElements>
</a:theme>'''

MASTER = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldMaster {P.NS}>
 <p:cSld>
  <p:bg><p:bgPr><a:solidFill><a:schemeClr val="lt1"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>
  <p:spTree>
   <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
   <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>
     <a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
   <p:sp><p:nvSpPr><p:cNvPr id="2" name="Unit band"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
    <p:spPr><a:xfrm><a:off x="0" y="{H - CM(1.1)}"/><a:ext cx="{W}" cy="{CM(1.1)}"/></a:xfrm>
     <a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
     <a:solidFill><a:schemeClr val="accent1"/></a:solidFill></p:spPr>
    <p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="zh-CN"/></a:p></p:txBody></p:sp>
   <p:sp><p:nvSpPr><p:cNvPr id="3" name="Title Placeholder"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>
     <p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>
    <p:spPr><a:xfrm><a:off x="{CM(1.5)}" y="{CM(0.9)}"/><a:ext cx="{W - CM(3.0)}" cy="{CM(2.0)}"/></a:xfrm></p:spPr>
    <p:txBody><a:bodyPr anchor="b"/><a:lstStyle/>
     <a:p><a:r><a:rPr lang="zh-CN" sz="2800" b="1"/><a:t>Title</a:t></a:r></a:p></p:txBody></p:sp>
   <p:sp><p:nvSpPr><p:cNvPr id="4" name="Body Placeholder"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>
     <p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>
    <p:spPr><a:xfrm><a:off x="{CM(1.5)}" y="{CM(3.3)}"/><a:ext cx="{W - CM(3.0)}" cy="{H - CM(5.0)}"/></a:xfrm></p:spPr>
    <p:txBody><a:bodyPr><a:normAutofit/></a:bodyPr><a:lstStyle/>
     <a:p><a:r><a:rPr lang="zh-CN" sz="1800"/><a:t>Body</a:t></a:r></a:p></p:txBody></p:sp>
  </p:spTree>
 </p:cSld>
 <p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2"
  accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6"
  hlink="hlink" folHlink="folHlink"/>
 <p:sldLayoutIdLst>
  <p:sldLayoutId id="2147483649" r:id="rId1"/>
  <p:sldLayoutId id="2147483650" r:id="rId2"/>
  <p:sldLayoutId id="2147483651" r:id="rId3"/>
 </p:sldLayoutIdLst>
 <p:txStyles><p:titleStyle><a:lvl1pPr><a:defRPr sz="2800" b="1"/></a:lvl1pPr></p:titleStyle>
  <p:bodyStyle><a:lvl1pPr><a:defRPr sz="1800"/></a:lvl1pPr></p:bodyStyle>
  <p:otherStyle><a:lvl1pPr><a:defRPr sz="1400"/></a:lvl1pPr></p:otherStyle></p:txStyles>
</p:sldMaster>'''


def layout(name, ltype, ph_xml):
    return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldLayout {P.NS} type="{ltype}" preserve="1">
 <p:cSld name="{name}">
  <p:spTree>
   <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
   <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>
     <a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
   {ph_xml}
  </p:spTree>
 </p:cSld>
 <p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:sldLayout>'''


PH_TITLE = f'''<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title 1"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>
  <p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>
 <p:spPr><a:xfrm><a:off x="{CM(1.5)}" y="{CM(0.9)}"/><a:ext cx="{W - CM(3.0)}" cy="{CM(2.0)}"/></a:xfrm></p:spPr>
 <p:txBody><a:bodyPr anchor="b"/><a:lstStyle/><a:p><a:r><a:rPr lang="zh-CN" sz="2800" b="1"/><a:t>Title</a:t></a:r></a:p></p:txBody></p:sp>'''

PH_CTR = f'''<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title 1"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>
  <p:nvPr><p:ph type="ctrTitle"/></p:nvPr></p:nvSpPr>
 <p:spPr><a:xfrm><a:off x="{CM(2.0)}" y="{CM(4.2)}"/><a:ext cx="{W - CM(4.0)}" cy="{CM(3.0)}"/></a:xfrm></p:spPr>
 <p:txBody><a:bodyPr anchor="b"/><a:lstStyle/><a:p><a:r><a:rPr lang="zh-CN" sz="3400" b="1"/><a:t>Title</a:t></a:r></a:p></p:txBody></p:sp>'''

PH_SUB = f'''<p:sp><p:nvSpPr><p:cNvPr id="3" name="Subtitle 2"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>
  <p:nvPr><p:ph type="subTitle" idx="1"/></p:nvPr></p:nvSpPr>
 <p:spPr><a:xfrm><a:off x="{CM(2.0)}" y="{CM(8.0)}"/><a:ext cx="{W - CM(4.0)}" cy="{CM(2.0)}"/></a:xfrm></p:spPr>
 <p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="zh-CN" sz="1800"/><a:t>Subtitle</a:t></a:r></a:p></p:txBody></p:sp>'''

PH_BODY = f'''<p:sp><p:nvSpPr><p:cNvPr id="3" name="Content 2"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>
  <p:nvPr><p:ph idx="1"/></p:nvPr></p:nvSpPr>
 <p:spPr><a:xfrm><a:off x="{CM(1.5)}" y="{CM(3.3)}"/><a:ext cx="{W - CM(3.0)}" cy="{H - CM(5.0)}"/></a:xfrm></p:spPr>
 <p:txBody><a:bodyPr><a:normAutofit/></a:bodyPr><a:lstStyle/><a:p><a:r><a:rPr lang="zh-CN" sz="1800"/><a:t>Body</a:t></a:r></a:p></p:txBody></p:sp>'''

CT = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Default Extension="png" ContentType="image/png"/>
<Default Extension="jpeg" ContentType="image/jpeg"/>
<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.template.main+xml"/>
<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>
<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>
<Override PartName="/ppt/slideLayouts/slideLayout2.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>
<Override PartName="/ppt/slideLayouts/slideLayout3.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>
<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>
</Types>'''


def write_template(path):
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="theme/theme1.xml"/>'
            '</Relationships>')
    pres = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<p:presentation {P.NS}>'
            f'<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            f'<p:sldSz cx="{W}" cy="{H}"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
    master_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
                   '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout2.xml"/>'
                   '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout3.xml"/>'
                   '<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
                   '</Relationships>')
    lay_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
                '</Relationships>')
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
                 '</Relationships>')
    if os.path.exists(path):
        os.remove(path)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CT)
        z.writestr("_rels/.rels", root_rels)
        z.writestr("ppt/presentation.xml", pres)
        z.writestr("ppt/_rels/presentation.xml.rels", rels)
        z.writestr("ppt/theme/theme1.xml", THEME)
        z.writestr("ppt/slideMasters/slideMaster1.xml", MASTER)
        z.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", master_rels)
        z.writestr("ppt/slideLayouts/slideLayout1.xml", layout("封面", "title", PH_CTR + PH_SUB))
        z.writestr("ppt/slideLayouts/slideLayout2.xml", layout("标题和内容", "obj", PH_TITLE + PH_BODY))
        z.writestr("ppt/slideLayouts/slideLayout3.xml", layout("仅标题", "titleOnly", PH_TITLE))
        for i in (1, 2, 3):
            z.writestr(f"ppt/slideLayouts/_rels/slideLayout{i}.xml.rels", lay_rels)
    return path


if __name__ == "__main__":
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "unit_deck_template.pptx")
    print(write_template(out))
