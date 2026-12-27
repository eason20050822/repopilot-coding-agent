from link_fields import parse_links


def test_cross_product_of_escaped_values_and_uri_symbols():
    for label in ["a,b;", r"x\";y,z", "east>west", 'L;<x,y>;"', "值;\\"]:
        quoted = label.replace("\\", "\\\\").replace('"', '\\"')
        for link in ("/a,b;c", "/a;b,c?x=,", "/a"):
            result = parse_links(f'<{link}>;title="{quoted}";rel=next, </foo>;rel=prev')
            assert [(r.target, r.parameters) for r in result] == [
                (link, {"title": label, "rel": "next"}),
                ("/foo", {"rel": "prev"}),
            ]
