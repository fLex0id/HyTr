package config

import "testing"

func TestStrictJSON(t *testing.T) {
	for _, s := range []string{`{"ip":"x","ip":"y","port":12}`, `{"ip":"x","port":12,"extra":1}`, `{"IP":"x","port":12}`, `{"ip":"x","port":12} {}`, `{"ip":"x","port":65536}`} {
		var e Endpoint
		if Decode([]byte(s), &e) == nil {
			t.Fatal(s)
		}
	}
}
